#!/usr/bin/env python3
"""gespraech.py – Momo hört zu, denkt mit Qwen3, antwortet mit seiner Stimme, zeigt Gefühle und bewegt die Antennen.

Kette:  ReSpeaker → Pegel-Erkennung → whisper-server (Deutsch) → llama-server (Qwen3 4B, Werkzeuge)
        → Qwen3-TTS (Momos Stimme, Referenz v3) → Lautsprecher + Mund im Display; Werkzeuge: gesicht, antennen, merken,
        kennenlernen, vergessen; optional grosshirn (weitere Sprachmodelle per API) und suchen (Internet), wissen.py.
Zustände (04_Software_Gehirn.md „Verhalten“): schläft → wach (Leerlauf / aufmerksam / Gespräch). Er schläft nach
SCHLAF_NACH ohne Person, Stimme und Berührung ein. Wach wird er durch ein Gesicht (ganz, begrüßt mit Namen oder fragt,
wer das ist), Berührung (ganz), Bewegung im Bild oder ein Geräusch (halb: schaut, hört, schläft nach HALBWACH wieder ein).
Erkennen: Gesicht (sehen.py, SFace) und Stimme (stimmerkennung.py, WeSpeaker), beides CPU, nur mit Einwilligung.
Messwerte (nur Zahlen, keine Inhalte): /opt/momo/messwerte.jsonl, Auswertung mit messwerte.py.
Wer er ist und woher er kommt: Systemanweisung unten (aus 03_copy/Charakter_Vorlage.md).
Gedächtnis: /opt/momo/gedaechtnis/momo.db (SQLite, bleibt auf dem Roboter). Merken nur mit Zustimmung,
            --gast = Gäste-Modus, speichert nichts und liest keine Personendaten vor.
Weckwort: Er antwortet, wenn „Momo“ im Satz vorkommt, danach 10 s lang auch ohne Namen (Gespräch läuft).

Aufruf auf dem Jetson (Python-Umgebung aus stimme_installieren.sh):
  /opt/momo/venv/bin/python ~/inbetriebnahme/gespraech.py
  … --text "Momo, wer bist du?"     ein Satz ohne Mikrofon (zum Testen)
  … --ohne-stimme                   Antwort nur als Text (wenn die Stimme noch nicht installiert ist)
  … --gast                          Gäste-Modus      … --immer   ohne Weckwort
Braucht: gehirn_installieren.sh, stimme_installieren.sh, sprachbefehl_test.py und feetech.py im selben Ordner.
"""
import difflib
import random
import argparse, json, os, re, sqlite3, subprocess, sys, threading, time, urllib.request, urllib.error, warnings, queue
if __name__ == "__main__":                # restloses Löschen (Einstellungen → Erweitert) vor allen Bausteinen, die Wissen einlesen
    import loeschen; loeschen.beim_start()
warnings.filterwarnings("ignore")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")   # weniger Verschnitt im knappen GPU-Speicher
HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import sprachbefehl_test as hoer          # Mikrofon, Pegel-Erkennung, whisper-server, Gesicht, Antennen
try: import wetter                        # Wetter vom Deutschen Wetterdienst für Momos Standort
except Exception: wetter = None
import schirm                             # Fenster oder Fernseher?
import hinschauen                         # „Guck dahin“: gezeigte Richtung aus dem Kamerabild
import selbstbild                         # sich selbst auf Bildschirm, Video, Foto erkennen
import wissen                             # weitere Sprachmodelle per API, Internetsuche (optional)
import mein_momo                          # Namen, Zuhause, eigene Geschichte nur aus privat/ (fehlt beim Nachbau: Momo startet leer)
try: import musik                         # Musik spielen (SoundCloud, Internetradio, eigene Dateien) und Takt finden
except Exception as _e: musik = None; print("Musik: aus –", repr(_e)[:100])
try: import alltag                        # Timer, Wecker, Erinnerungen, Nachrichten zwischen Menschen, Listen
except Exception as _e: alltag = None; print("Alltag: aus –", repr(_e)[:100])

WECKWORT = re.compile(r"\b(momo|mo mo|momu|momos|mommo|nomo|bomo|moumou|momoh)\b")
SEHEN = None                               # sehen (Gesicht finden, Blick folgen, wiedererkennen)
STIMMEN = None                             # stimmerkennung (Stimme wiedererkennen)
VAD = None                                 # vad (ist in der Aufnahme wirklich Sprache?)
EREIGNIS = None                            # ereignisse (Husten, Niesen, Lachen statt eines Satzes)
MOMO = None                                # laufender Momo (für Prüfsuite und Fehlersuche)
BLICK = None                               # momo_blick (Live-Ansicht im Browser), wird in main() geladen


def ram_gesamt():
    """Arbeitsspeicher des Moduls in MB (MemTotal): Orin Nano 8 GB ≈ 7600, Orin NX 16 GB ≈ 15600."""
    try:
        for z in open("/proc/meminfo"):
            if z.startswith("MemTotal"): return int(z.split()[1]) // 1024
    except OSError:
        pass
    return 0


GROSS = ram_gesamt() >= 12000                # 16-GB-Modul: großzügige Einstellungen, sonst Sparbetrieb für 8 GB


def frei():
    """Freier Speicher in MB (MemAvailable), für das Protokoll beim Laden."""
    try:
        for z in open("/proc/meminfo"):
            if z.startswith("MemAvailable"): return int(z.split()[1]) // 1024
    except OSError:
        pass
    return -1


def lautstaerke_max(karte):
    """Alle Wiedergabe-Regler des ReSpeaker auf 100 % (nach dem Einschalten oft leiser). Mikrofon bleibt unverändert."""
    try:
        z = subprocess.run(["amixer", "-c", karte, "scontents"], capture_output=True, text=True, timeout=5).stdout
        gesetzt, alle = [], []
        for block in re.split(r"(?m)^Simple mixer control ", z)[1:]:
            m = re.match(r"'([^']+)',(\d+)", block)
            if not m: continue
            n = m.group(1)
            fae = (re.search(r"Capabilities:\s*(.*)", block) or [None, "?"])[1].strip()
            alle.append(f"{n} [{fae}]")
            if "pvolume" in fae.split():                    # nur Wiedergabe; Mikrofon (cvolume) bleibt unverändert
                subprocess.run(["amixer", "-c", karte, "-q", "sset", n, "100%", "unmute"], capture_output=True, timeout=5)
                gesetzt.append(n)
        print(f"Lautstärke: {', '.join(gesetzt) or 'kein Wiedergabe-Regler'} auf 100 %  (Regler der Karte: {'; '.join(alle) or 'keine'})")
    except Exception as e:
        print("Lautstärke nicht gesetzt:", e)


def cache_frei():
    """Datei-Zwischenspeicher freigeben (sudo-Regel aus dienst_einrichten.sh, ohne Passwort)."""
    try:
        subprocess.run(["sudo", "-n", "/usr/local/bin/momo-cache-frei"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        pass


def auslagern(wann=""):
    """Kalte Speicherseiten des Dienstes auf die NVMe-Auslagerung schieben (Helfer aus dienst_einrichten.sh). → MB gewonnen."""
    if not os.path.exists("/usr/local/bin/momo-auslagern"): return 0
    v = frei()
    try:
        r = subprocess.run(["sudo", "-n", "/usr/local/bin/momo-auslagern", "3000"], capture_output=True, text=True, timeout=90)
        n = frei()
        print(f"Ausgelagert auf die NVMe {wann}: frei {v} → {n} MB  ({(r.stdout or r.stderr).strip()[:120]})")
        return n - v
    except (OSError, subprocess.TimeoutExpired) as e:
        print("Auslagern nicht möglich:", e); return 0


def E(art, text=""):
    """Ereignis für die Live-Ansicht (was Momo sieht und denkt)."""
    if BLICK: BLICK.ereignis(art, text)


def ST(modell, ort, ein, aus, text_ein=None, text_aus=None):
    """Token eines Modell-Aufrufs für die Seite „Statistik“ zählen. Fehlen die Zahlen vom Server (ein/aus None), wird aus
    der Textlänge geschätzt und so gekennzeichnet."""
    try:
        import statistik
        gesch = ein is None or aus is None
        if ein is None: ein = statistik.schaetzen(text_ein if isinstance(text_ein, str) else json.dumps(text_ein, ensure_ascii=False) if text_ein else "")
        if aus is None: aus = statistik.schaetzen(text_aus or "")
        statistik.tokens(modell, ort, ein, aus, gesch)
    except Exception: pass


def _lokal_name(nachrichten=None):
    if ZWEI["an"] and hat_bild(nachrichten): return os.path.basename(LLM_BILD).replace(".gguf", "")
    return os.path.basename(GEHIRN.get("modell") or LLM).replace(".gguf", "")


def B(aufgabe, modell, ort="Jetson"):
    """Für die Live-Ansicht: wer diese Aufgabe als Nächstes erledigen würde (siehe momo_blick.bereit)."""
    if BLICK and hasattr(BLICK, "bereit"):
        try: BLICK.bereit(aufgabe, modell, ort)
        except Exception: pass


def M(aufgabe, modell, ort="Jetson", zaehlen=True):
    """Für die Übersicht „Wer macht was“ in der Live-Ansicht: welches Modell hat diese Aufgabe gerade erledigt, und wo."""
    if BLICK and hasattr(BLICK, "modell"):
        try: BLICK.modell(aufgabe, modell, ort, zaehlen)
        except Exception: pass


def modelle_satz():
    """Welche Modelle Momo gerade benutzt und wo sie rechnen (aus der Übersicht „Wer macht was“ der Live-Ansicht), dazu das große
    Gehirn und das Ersatz-Gehirn auf dem Jetson. Nur Namen von Modellen und Rechnern, keine Adressen und keine Zugangsdaten."""
    teile = []
    for aufgabe, m in sorted(((getattr(BLICK, "MODELLE", None) or {}) if BLICK else {}).items()):
        if not isinstance(m, dict) or not m.get("modell"): continue
        wo = "auf dir selbst (Jetson)" if m.get("ort") == "Jetson" else "über das Internet" if m.get("ort") == "Internet" else f"auf dem Rechner {m.get('ort')}"
        teile.append(f"{aufgabe}: {m['modell']} {wo}")
    eigene_ = [q for q in (wissen.eigene() if hasattr(wissen, "eigene") else []) if q.get("MODELL")]
    if eigene_:
        q = eigene_[0]
        teile.append(f"Dein großes Gehirn ist {q['MODELL']} auf dem eigenen Server {q.get('NAME', '?')}, nicht in einer fremden Cloud"
                     + ("; gerade erreichbar" if fern_gehirn() is not None else "; gerade nicht erreichbar oder abgeschaltet"))
    elif wissen.LLMS:
        teile.append("Großes Gehirn: " + ", ".join(f"{q['MODELL']} ({q.get('NAME', '?')})" for q in wissen.LLMS))
    else:
        teile.append("Ein großes Gehirn ist nicht eingerichtet, du denkst nur auf dem Jetson")
    teile.append(f"Ohne großes Gehirn denkst du auf dem Jetson mit {_lokal_name()}" + (", zum genauen Hinsehen mit Qwen3-VL-4B" if BILD.get("da") else ""))
    teile.append("Gesichter findest und erkennst du mit YuNet und SFace auf dem Jetson" + ("; Husten, Niesen und Lachen hörst du mit YAMNet" if EREIGNIS else ""))
    return "Deine Modelle: " + ". ".join(teile) + "."


def selbst_auskunft():
    """Messwerte (Jetson, Pi, Akku, ab wann ihm warm ist) und Modelle als Text für die Lage. Fehlt etwas, steht es ehrlich da."""
    try:
        import vital
        werte = zahlen_ausschreiben(vital.selbst_satz({w: g[0] for w, g in WAERME_GRENZEN.items()}))
    except Exception as e:
        werte = f"Deine Messwerte sind gerade nicht lesbar ({type(e).__name__})."
    try: mod = modelle_satz()
    except Exception as e: mod = f"Welche Modelle laufen, ist gerade nicht lesbar ({type(e).__name__})."
    return werte + " " + mod


_MESS_SPERRE = threading.Lock()


def messen(art, **werte):
    """Messwert für Abnahme und Fehlersuche (nur Zahlen und Zustände, nie Gesagtes oder Namen)."""
    z = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "art": art, **werte}
    try:
        with _MESS_SPERRE:
            if os.path.exists(MESSWERTE) and os.path.getsize(MESSWERTE) > 2_000_000:
                os.replace(MESSWERTE, MESSWERTE + ".alt")
            with open(MESSWERTE, "a") as f: f.write(json.dumps(z, ensure_ascii=False) + "\n")
    except OSError:
        pass

LLAMA = "/opt/momo/llama.cpp/build/bin/llama-server"
LLM_QWEN = "/opt/momo/modelle/Qwen3-4B-Q4_K_M.gguf"
# Rede-Gehirn Gemma 4 E2B. Vergleich im Container
# mit denselben 12 Sätzen : erkennt Verhörtes, nutzt das Gedächtnis, Sachfragen richtig, Name
# richtig, 2,9-mal so schnell wie Qwen3-4B. Liegt die Datei nicht da oder startet sie nicht, redet Momo weiter mit Qwen3-4B.
# MOMO_REDEGEHIRN=qwen schaltet zurück.
LLM_GEMMA = "/opt/momo/modelle/gemma-4-E2B_q4_0-it.gguf"
REDEGEHIRN = os.environ.get("MOMO_REDEGEHIRN", "gemma")
LLM = LLM_GEMMA if REDEGEHIRN != "qwen" and os.path.exists(LLM_GEMMA) else LLM_QWEN
BEDARF_GEMMA_MEHR = 900            # MB mehr als Qwen3-4B (Datei 3,12 statt 2,33 GiB); MESSEN am Jetson
# Gehirn, das auch Bilder versteht (– die Gegenstands-Erkennung kennt nur 80
# Klassen). Qwen3-VL-4B ist dasselbe Sprachmodell wie Qwen3-4B plus ein „Auge“ (mmproj, 454 MB): ein Modell für Reden und
# Sehen. Liegen beide Dateien da und passt es in den Speicher, nimmt Momo dieses Gehirn. MOMO_BILDGEHIRN=0 schaltet es ab.
LLM_BILD = "/opt/momo/modelle/Qwen3VL-4B-Instruct-Q4_K_M.gguf"
LLM_BILD_AUGE = "/opt/momo/modelle/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf"
BEDARF_BILD = 4000                 # MB, geschätzt (Qwen3-4B 3338 + Auge); MESSEN am Jetson
BILD = {"an": False, "da": False, "letzter_blick": 0.0, "raum": "", "bild_bis": 0.0}   # an: Bild-Gehirn läuft gerade; da: es ist verfügbar
GEHIRN_MODUS = os.environ.get("MOMO_GEHIRN", "wechsel")
GEHIRN = {"p": None, "modell": None, "l": threading.Lock()}
BILD_HALTEN = 120                  # s bleibt das Bild-Gehirn nach einer Seh-Frage geladen (für Nachfragen)
S_SCHAU = ["Moment, ich schau genau hin.", "Warte, ich seh mir das an.", "Zeig mal, ich schau hin.", "Sekunde, ich guck genau.", "Lass mich kurz hinsehen."]
# Jeder Befehl bekommt eine Rückmeldung (
# geben, wie ‚sag Bescheid, wenn du etwas brauchst‘ … er muss immer feedbacken“).
S_RUHE = ["Alles klar, ich bin still. Sag Momo, wenn du mich brauchst.", "Okay, ich bin leise. Sag Bescheid, wenn du etwas brauchst.",
          "Verstanden, ich halte mich zurück. Ruf mich einfach, wenn was ist."]
# Still sein auf Zuruf, in Deutsch, Englisch und Vietnamesisch (
# andere Wörter in Deutsch, Englisch und Vietnamesisch sollten ihn auch triggern“).
RUHE = re.compile(
    r"\b(sei (jetzt |mal |bitte |endlich )*(still|ruhig|leise)|(still|ruhig|leise|ruhe) jetzt|halt (mal |jetzt |bitte |endlich )*(den mund|die klappe|den rand|die schnauze|die fresse)"
    r"|klappe( zu)?|schnauze|mund zu|pst+|psst+|schweig|schweige|sei schweigsam|gib (mal |jetzt |endlich )*ruhe|ruhe bitte|hör (jetzt |mal |bitte |endlich )*auf|jetzt aufhören"
    r"|es reicht|das reicht( jetzt)?|genug (jetzt|geredet)|nerv nicht|du nervst|lass mich (mal |jetzt |bitte )*in ruhe|sei nicht so laut|nicht jetzt|red(e)? nicht( mehr)?|nicht (mehr )?reden"
    # Englisch
    r"|shut up|be quiet|quiet (now|please)|keep quiet|silence|stop talking|stop it|shush|hush|zip it|that'?s enough|enough (now|talking)|leave me alone|not now"
    # Vietnamesisch: im lặng / im đi / im mồm / yên lặng / trật tự / đừng nói nữa / thôi đi / đủ rồi
    r"|im lặng|im đi|im mồm|im miệng|yên lặng|yên nào|trật tự|đừng nói( nữa)?|thôi đi|đủ rồi|để tôi yên"
    r"|c[aá]llate|silencio|guarda silencio|ya basta|basta ya|d[eé]jame en paz|no hables( m[aá]s)?)\b", re.I)
RUHE_DAUER = 600


def ruhe_bitte(text):
    """Gilt der Satz Momo als Bitte um Ruhe? Kurz oder mit „Momo“. Ein langer Satz ohne Namen ist Gerede im Raum: 40 machte
    „… in die erste Scheibe. Gar nicht Siedelscheibe. Schweig!“ ihn für zehn Minuten still."""
    return bool(RUHE.search(text or "")) and (len(re.findall(r"\w+", text)) <= 8 or bool(re.search(r"\bmomo\b", text, re.I)))
# Ausschalten auf Zuruf (
# über Hey Momo, Hallo Momo oder eines der anderen Wörter“). Aus heißt: Musik aus, kein Wort mehr, keine Regung auf Gesichter,
# Geräusche oder Fernseher, ohne Zeitgrenze. Er hört nur noch auf seinen Namen. Das Programm läuft weiter (sonst könnte er
# „Hallo Momo“ nicht hören). Sicher geht es außerdem ohne Stimme: Knopf in der Live-Ansicht, Taste am Controller.
# Für die Motoren bleibt der Not-Aus-Taster zuständig, nicht dieser Befehl.
AUS = re.compile(
    r"\b(schalt(e|est)? (du )?(dich )?(jetzt |mal |bitte |endlich |sofort )*(aus|ab)|(aus|ab)schalten|(schalt|mach|geh) (dich )?(jetzt |mal |bitte |sofort )*(aus|off)"
    r"|(momo|mo)\W+(jetzt |bitte |sofort )?(aus|off|ausschalten|abschalten)|aus\W+(momo|mo)|fahr (dich )?(jetzt |mal |bitte )*(runter|herunter)"
    r"|switch (yourself )?off|turn (yourself )?off|shut ?down|power (down|off)|tắt (đi|máy|nguồn)|apágate)\b", re.I)
_AUS_FUELL = r"(?:(?:jetzt|mal|bitte|endlich|sofort|du|doch|auch|nun|please|now)\W+)*"
_AUS_WEITER = re.compile(
    rf"\bfahre?\W+{_AUS_FUELL}dich\W+{_AUS_FUELL}(?:runter|herunter)\b|\bschalk?te?\W+{_AUS_FUELL}dich\W+{_AUS_FUELL}(?:aus|ab)\b|\bmache?\W+{_AUS_FUELL}dich\W+{_AUS_FUELL}aus\b"
    rf"|^\W*{_AUS_FUELL}(?:ausschalten|abschalten|ausmachen|herunterfahren|runterfahren)\W*(?:bitte\W*)?$"
    rf"|^\W*(?:please\W+)?(?:shut\W*(?:yourself\W+)?down|shut\W*off|power\W*(?:yourself\W+)?(?:off|down|of)|turn\W+(?:yourself\W+)?off|switch\W+(?:yourself\W+)?off)\W*(?:please|now)?\W*$", re.I)
_AUS_VERHOERT = re.compile(rf"\bschal\w*\W+(?:(?:ich|mich|sich|dir|dicht|nicht)\W+)?{_AUS_FUELL}(?:aus|ab)\W*$|\bpower\W+of\b", re.I)
_AUS_NAME_WORT = re.compile(r"\b(?:momo|mo mo|mo|momu|momos|mommo|nomo|bomo|momoh)\b", re.I)


def aus_deuten(text):
    """Kurzer Satz, der Ausschalten meint, aber anders gesagt oder verhört ist → der feste Befehl (mit „Momo“, wenn der Name fiel). Sonst text."""
    t = text or ""
    if AUS.search(t) or len(re.findall(r"\w+", t)) > 8 or re.search(r"\b(?:wenn|warum|wie|kann|soll|will|noch nicht|später|gleich|never|don't|not)\b", t, re.I): return text
    mit = bool(_AUS_NAME_WORT.search(t)); ohne = _AUS_NAME_WORT.sub(" ", t)
    ohne = re.sub(r"^[\s,.!?]*(?:hey|hallo|okay|ok)?[\s,.!?]+|[\s,]+$", "", " " + ohne, flags=re.I)
    if _AUS_WEITER.search(ohne) or (mit and _AUS_VERHOERT.search(ohne)): return "Momo, schalt dich aus." if mit else "Schalt dich aus."
    if mit and re.fullmatch(r"\W*(?:schlafen|schlaf)\W*", ohne, re.I): return "Momo, geh schlafen."
    return text


_AUS_ANDERES = re.compile(r"\b(?:sieht|siehst|sehen|seht|komm\w*|licht\w*|lampe\w*|fernseh\w*|tv|musik|radio|computer|laptop|rechner|handy|drucker|heizung|wie|warum)\b", re.I)


def aus_gemeint(text):
    """Meint der Satz Momo selbst? AUS allein trifft auch „Den Computer bitte ausschalten“ und „Das sieht gut aus, Momo“."""
    if not AUS.search(text or "") or _AUS_ANDERES.search(text): return False
    return bool(_AUS_NAME_WORT.search(text) or re.search(r"\b(?:dich|yourself)\b", text, re.I) or _AUS_WEITER.search(text))


S_AUS = ["Ich schalte mich aus. Sag Hallo Momo, dann bin ich wieder da.", "Okay, ich bin dann aus. Mit Hallo Momo weckst du mich wieder.",
         "Gut, ich schalte ab. Ruf Momo, wenn du mich brauchst.", "Alles klar, ich mache aus. Hallo Momo holt mich zurück."]
S_AN = ["Da bin ich wieder."]
# Richtig ausschalten (
# mehr anmachen. Also über sein Dashboard muss er eingeschaltet werden können“; Antworten 17:3x: Programm ganz beenden, nur übers
# Dashboard wieder an, Beine stehen lassen). Nach dem Ja auf die Rückfrage beendet Momo sein Programm (systemctl stop momo): Gehirn,
# Whisper, Kamera, Mikrofon und Speicher sind frei, Jetson und Netz laufen weiter. Unter der Adresse des Dashboards antwortet dann
# der Einschalt-Dienst (momo_schalter.py) mit „Momo ist aus – Einschalten“. Das Rückenmark merkt, dass kein Befehl mehr kommt, und
# hält den Stand (Herzschlag); stromlos nur über den Not-Aus. Ist der Einschalt-Dienst nicht eingerichtet (dienst_einrichten.sh),
# beendet Momo nichts (er käme sonst nicht mehr an) und bleibt wie bisher still, bis „Hallo Momo“.
ECHT_AUS = os.environ.get("MOMO_ECHT_AUS", "1") == "1"
AUS_DATEI = os.environ.get("MOMO_AUS_DATEI", "/opt/momo/wissen/aus.json")
SCHALTER_DIENST = "/etc/systemd/system/momo-schalter.service"
# Beim Ausschalten (
# und auch so bleiben, erst wenn er aktiv wird, kommen die Antennen nach oben“): Gesicht „schlafend“, Eigenleben der Firmware aus
# ({"t":"idle","on":false}, sonst blinzelt und wechselt das Gesicht nach 30 s ohne Gehirn von selbst), Hintergrundlicht 0. Antennen in
# die Endstellung der Geste „Einschlafen“ (gesten.py: „Antennen ganz unten“), Drehmoment bleibt an: die Servos halten die Stellung
# auch ohne Programm. Beim nächsten Start setzt Koerper Licht und Eigenleben zurück, der Start-Schritt hält die Antennen unten,
# erst „Gehirn bereit“ hebt sie.
HALS_FOLGEN = os.environ.get("MOMO_KOPF_FOLGEN", "1") != "0"     # Kopf folgt mit der Kamera dem Menschen (hals.py, Hals am Jetson)
ANT_AUS = (125, 125)                       # MESSEN: ganz unten am echten Teil (ohne bestätigte Richtung begrenzt antennen.py auf 30°)
GESICHT_HELL = int(os.environ.get("MOMO_GESICHT_HELL", "60"))      # Helligkeit beim Start (Firmware-Vorgabe 60 %)
S_AUS_ECHT = ["Ich schalte mich jetzt aus. Einschalten kannst du mich über mein Dashboard.",
              "Okay, ich mache aus. Über das Dashboard holst du mich wieder zurück.", "Gut, ich schalte mich ab. Im Dashboard machst du mich wieder an."]


def echt_aus_bereit():
    """Kann Momo sein Programm beenden und kommt danach übers Dashboard wieder an? Einschalt-Dienst eingerichtet und sudo-Regel da."""
    if not ECHT_AUS or not os.path.exists(SCHALTER_DIENST): return False
    try: return subprocess.run(["sudo", "-n", "-l", "/usr/bin/systemctl", "stop", "momo"], capture_output=True, timeout=5).returncode == 0
    except Exception: return False


def programm_beenden(wie):
    """aus.json schreiben (Zeit und Art, für die Einschalt-Seite) und das eigene Programm beenden (systemd stoppt den ganzen Dienst)."""
    try:
        tmp = AUS_DATEI + ".neu"
        with open(tmp, "w", encoding="utf-8") as f: json.dump({"zeit": time.strftime("%Y-%m-%d %H:%M"), "wie": wie}, f)
        os.replace(tmp, AUS_DATEI)
    except OSError as e: print("  Ausschalten: aus.json nicht geschrieben –", repr(e)[:80])
    print(f"  Ausschalten: Programm wird beendet ({wie}); einschalten über das Dashboard", flush=True); E("zustand", "aus (Programm beendet)")
    subprocess.Popen(["sudo", "-n", "/usr/bin/systemctl", "stop", "momo"])
# Ausschalten in zwei Schritten (
# schalte dich aus. Er fragt dann, ob er sich abschalten soll, und bekommt dann ein weiteres Feedback – nicht, dass er sich abschaltet,
# nur weil er etwas gehört hat. Er muss dabei definitiv angesprochen werden und eine Bestätigung bekommen, wie eine Art 2-Faktor“).
# Löst die Regel vom 14.11. („Momo, aus“ wirkt sofort) ab. Schritt 1: der Befehl mit „Momo“ im Satz (getippt gilt als angesprochen).
# Schritt 2: ein klares Ja innerhalb von AUS_FRAGE_S. Alles andere: er bleibt an.
AUS_VORBEHALT = re.compile(r"\b(aber|später|gleich|noch nicht|nicht|erst|warte|moment|vielleicht)\b", re.I)      # „Ja, aber erst später“: kein Ja
AUS_FRAGE_S = 30.0
S_AUS_FRAGE = ["Soll ich mich wirklich ausschalten? Sag Ja oder Nein.", "Ich soll mich ausschalten, richtig? Sag bitte Ja oder Nein.", "Wirklich ausschalten? Ja oder Nein."]
S_AUS_BLEIBT = ["Okay, ich bleibe an.", "Gut, dann bleibe ich wach.", "Alles klar, ich bleibe da."]
S_AUS_NOCHMAL = ["Ich habe dich nicht sicher verstanden. Soll ich mich ausschalten? Sag laut Ja oder Nein."]
MEDIEN_SAETZE, MEDIEN_FENSTER, MEDIEN_HALTEN = 3, 75.0, 90.0
MEDIEN_SCHIRM_S = 600.0


def medien_belegt(zeiten, jetzt, schirm_lief):
    """Fernseh-Modus aus fremden Sätzen: genug fremde Sätze (medien_modus) und eben ein laufender Bildschirm gesehen."""
    return bool(schirm_lief) and medien_modus(zeiten, jetzt)


def schirm_lief():
    """Hat die Kamera in den letzten MEDIEN_SCHIRM_S ein Gesicht auf einem Bildschirm gesehen? Ohne Kamera: True (wie bisher)."""
    if SEHEN is None or not hasattr(SEHEN, "schirm_laeuft"): return True
    return SEHEN.schirm_laeuft(MEDIEN_SCHIRM_S)


def medien_modus(zeiten, jetzt):
    """zeiten = Zeitpunkte fremder Sätze, die nicht an Momo gingen. → läuft gerade Fernseher/Video/Radio?"""
    z = [t for t in zeiten if jetzt - t <= MEDIEN_FENSTER + MEDIEN_HALTEN]
    if not z or jetzt - z[-1] > MEDIEN_HALTEN: return False
    return any(z[i + MEDIEN_SAETZE - 1] - z[i] <= MEDIEN_FENSTER for i in range(len(z) - MEDIEN_SAETZE + 1))


HOER_VERGLEICH = int(os.environ.get("MOMO_HOER_VERGLEICH", "0"))
_hv = {"n": 0, "sperre": threading.Lock()}

# Mikrofon-Kanäle vergleichen. Das ReSpeaker Lite liefert zwei Kanäle; was auf welchem liegt, steht für die USB-Firmware
# nicht in der Doku des Herstellers. Momo mischt beide („mittel“). Ob ein Kanal allein besser versteht, misst der Hörtest – den muss ein
# Mensch sprechen. Diese Messung braucht niemanden: Bei den ersten KANAL_ZAHLEN Sätzen nach dem Start stehen Pegel je Kanal, Gleichlauf und
# Versatz der Kanäle im Protokoll; die ersten KANAL_VERGLEICH klar verstandenen, nicht beantworteten Sätze hört Whisper im Hintergrund
# zusätzlich je Kanal einzeln. Danach steht eine Zeile „Mikrofon-Kanäle, Ergebnis“ im Protokoll. Umgestellt wird nichts: Ohne den
# richtigen Text ist Whispers Sicherheit nur ein Hinweis. Der Ton bleibt auf dem Roboter. 0 = aus.
KANAL_VERGLEICH = int(os.environ.get("MOMO_KANAL_VERGLEICH", "8"))
KANAL_ZAHLEN = int(os.environ.get("MOMO_KANAL_ZAHLEN", "30"))
KANAL_VERSATZ_MAX = 0.05                   # s: so weit wird nach dem Versatz zwischen den Kanälen gesucht
_kv = {"n": 0, "z": 0, "w": []}


def stereo_zum_satz(pcm):
    """Beide Mikrofon-Kanäle zu diesem Satz aus dem Ringspeicher (S16_LE, abwechselnd). None, wenn der Satz dort nicht mehr ganz liegt."""
    ring = getattr(hoer, "MIKRO", {}).get("ring")
    if ring is None or getattr(hoer, "KANAELE", 1) != 2 or not pcm or len(pcm) < 16000: return None
    import numpy as np
    roh = b"".join(d for _t, d in list(ring)); roh = roh[:len(roh) // 4 * 4]
    a = np.frombuffer(roh, np.int16).reshape(-1, 2).astype(np.int32)
    k = getattr(hoer, "MIKRO", {}).get("kanal")
    mono = (a[:, 0] if k == "0" else a[:, 1] if k == "1" else (a[:, 0] + a[:, 1]) >> 1).astype(np.int16).tobytes()
    i = mono.rfind(pcm[:9600])
    if i < 0 or i % 2 or mono[i:i + len(pcm)] != pcm: return None      # nicht (mehr) da, oder der Satz hat eine Lücke (Momo sprach dazwischen)
    st = roh[i * 2:i * 2 + len(pcm) * 2]
    return st if len(st) == len(pcm) * 2 else None


def kanal_werte(stereo):
    """Ohne Whisper: Pegel je Kanal (dB), Gleichlauf (1 = gleich, 0 = verschieden, −1 = gegenphasig), Versatz von Kanal 1 gegen Kanal 0 in ms
    (positiv: Kanal 1 kommt später) und die Übereinstimmung der Kanäle bei diesem Versatz."""
    import numpy as np
    a = np.frombuffer(stereo[:len(stereo) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32) / 32768
    x, y = a[:, 0] - a[:, 0].mean(), a[:, 1] - a[:, 1].mean()
    nx, ny = float(np.sqrt((x ** 2).sum())), float(np.sqrt((y ** 2).sum()))
    w = {"db0": 20 * np.log10(nx / np.sqrt(len(x)) + 1e-9), "db1": 20 * np.log10(ny / np.sqrt(len(y)) + 1e-9), "gleich": 0.0, "versatz_ms": 0.0, "passung": 0.0}
    if nx < 1e-6 or ny < 1e-6: return w
    n = 1 << int(np.ceil(np.log2(2 * len(x)))); g = int(KANAL_VERSATZ_MAX * hoer.RATE)
    kk = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n) / (nx * ny)
    kand = np.concatenate([kk[-g:], kk[:g + 1]]); j = int(np.argmax(kand)); fein = 0.0
    if 0 < j < len(kand) - 1:                                      # Scheitel zwischen den Abtastwerten (Parabel durch drei Punkte)
        l, m, r = kand[j - 1], kand[j], kand[j + 1]
        if l - 2 * m + r < 0: fein = float(0.5 * (l - r) / (l - 2 * m + r))
    w.update(gleich=float(kk[0]), versatz_ms=(j - g + fein) * 1000 / hoer.RATE, passung=float(kand[j]))
    return w


def kanal_vergleich(stereo, w, text_m, lp_m, sprache="de"):
    """Whisper hört den Satz je Kanal einzeln (im Hintergrund). Schreibt eine Zeile je Satz und nach KANAL_VERGLEICH Sätzen das Ergebnis."""
    if not _hv["sperre"].acquire(blocking=False): _kv["n"] -= 1; return
    try:
        teile = []
        for k in ("0", "1"):
            try: tx, lp = hoer._anfrage(hoer.ein_kanal(stereo, k), sprache, still="werte")
            except Exception as e: tx, lp = f"(Fehler {type(e).__name__})", None
            w["lp" + k] = lp
            teile.append(f"Kanal {k}: Sicherheit {lp if lp is not None else '?'}, " + ("gleicher Text" if hoer.norm(tx) == hoer.norm(text_m) else f"„{tx[:70]}“"))
        w["lpm"] = lp_m; _kv["w"].append(w)
        print(f"  Mikrofon-Kanäle, Whisper je Kanal ({len(stereo) / 4 / hoer.RATE:.1f} s Ton; gemischt: Sicherheit {lp_m}): " + " | ".join(teile), flush=True)
        if len(_kv["w"]) == KANAL_VERGLEICH: print("  " + kanal_ergebnis(_kv["w"]), flush=True); E("info", kanal_ergebnis(_kv["w"]))
    finally:
        _hv["sperre"].release()


def kanal_ergebnis(werte):
    """Eine Zeile aus den Vergleichen: Whispers Sicherheit im Mittel je Kanal und gemischt, Gleichlauf und Versatz im Mittel."""
    def m(k):
        v = [w[k] for w in werte if isinstance(w.get(k), (int, float))]
        return sum(v) / len(v) if v else None
    def f(v, n=2): return "?" if v is None else f"{v:.{n}f}"
    return (f"Mikrofon-Kanäle, Ergebnis nach {len(werte)} Sätzen: Whispers Sicherheit im Mittel Kanal 0 {f(m('lp0'))}, Kanal 1 {f(m('lp1'))}, gemischt {f(m('lpm'))} "
            f"(näher an 0 = sicherer); Pegel Kanal 0 {f(m('db0'), 0)} dB, Kanal 1 {f(m('db1'), 0)} dB; Gleichlauf {f(m('gleich'))}, Versatz {f(m('versatz_ms'))} ms. "
            f"Eingestellt ist: {getattr(hoer, 'MIKRO', {}).get('kanal', '?')}.")


def hoer_vergleich(pcm, text_voll, t_voll, sprache="de"):
    if not _hv["sperre"].acquire(blocking=False): return
    try:
        dauer, teile = len(pcm) / 2 / hoer.RATE, []
        for ctx in (768, 512):
            if ctx < dauer * 50 + 64: continue                    # Fenster kürzer als der Satz: sinnlos
            t = time.monotonic()
            try: tx = hoer._anfrage(pcm, sprache, still=True, audio_ctx=ctx)
            except Exception as e: teile.append(f"Fenster {ctx}: Fehler {type(e).__name__}"); continue
            teile.append(f"Fenster {ctx}: {time.monotonic() - t:.2f} s, " + ("gleich" if hoer.norm(tx) == hoer.norm(text_voll) else f"anders: „{tx[:90]}“"))
        if teile: print(f"  Hören-Vergleich ({dauer:.1f} s Ton, volles Fenster {t_voll:.2f} s): " + " | ".join(teile))
    finally:
        _hv["sperre"].release()


# Rauschfilter messen (MOMO_RAUSCHFILTER=messen): Die ersten RAUSCHFILTER_VERGLEICH klar verstandenen, nicht beantworteten Sätze hört
# Momo im Hintergrund ein zweites Mal, gefiltert, und schreibt beide Ergebnisse ins Protokoll. Geantwortet wird immer auf den rohen Satz.
try:
    import rauschfilter as _rf
    RAUSCHFILTER_MESSEN = _rf.MODUS == "messen"
except Exception: RAUSCHFILTER_MESSEN = False
RAUSCHFILTER_VERGLEICH = int(os.environ.get("MOMO_RAUSCHFILTER_VERGLEICH", "20"))
_rv = {"n": 0}


def rauschfilter_vergleich(pcm, text_roh, lp_roh, sprache="de"):
    if not _hv["sperre"].acquire(blocking=False): return
    try:
        t = time.monotonic(); gef = hoer.entrauschen(pcm, immer=True); t_f = time.monotonic() - t
        alt = dict(hoer.LETZTE)
        try: tx = hoer._anfrage(gef, sprache); lp = hoer.LETZTE.get("logprob")
        finally: hoer.LETZTE.clear(); hoer.LETZTE.update(alt)
        print(f"  Rauschfilter-Vergleich ({len(pcm) / 2 / hoer.RATE:.1f} s Ton, Filter {t_f * 1000:.0f} ms): roh Sicherheit {lp_roh if lp_roh is not None else float('nan'):.2f}, "
              f"gefiltert {lp if lp is not None else float('nan'):.2f}; " + ("Text gleich" if hoer.norm(tx or "") == hoer.norm(text_roh) else f"gefiltert anders: „{(tx or '(verworfen)')[:90]}“"), flush=True)
    except Exception as e:
        print("  Rauschfilter-Vergleich:", repr(e)[:100])
    finally:
        _hv["sperre"].release()


def kennenlern_offen(momo):
    """Wartet Momo gerade auf einen Namen (eben „Wer bist du?“ gefragt) oder auf das Ja zum Merken des Gesichts?"""
    jetzt = time.time()
    return bool((momo.merken_frage and jetzt - momo.merken_frage[1] < 90) or jetzt - getattr(momo, "name_gefragt_t", 0) < 60)


TELEFON_SATZ = re.compile(r"\b(ich telefonier\w*|telefonier\w* (gerade|grad|kurz|jetzt)|(ich )?bin (gerade |grad |kurz |jetzt )?am telefon(ieren)?"
                          r"|ich (muss|geh|gehe) (mal |kurz |jetzt |gerade )*(telefonieren|ans telefon|ran)|(ich )?(hab|habe) (gerade |grad |jetzt )?(einen |ein )?(anruf|telefonat)"
                          r"|(das )?telefon klingelt|(mein )?handy klingelt)\b", re.I)
TELEFON_ENDE = re.compile(r"\b(fertig (mit )?telefonier\w*|(hab|habe) aufgelegt|aufgelegt|telefonat (ist )?(zu ende|vorbei|beendet)|bin (jetzt )?fertig|bin wieder da)\b", re.I)
TELEFON_HALTEN = 90.0                      # s ohne gehörten Satz, dann endet der Telefon-Modus
TELEFON_MAX = 1800.0                       # s: spätestens dann endet er (30 min)
TELEFON_HANDY_S = 90.0                     # s: so lange gilt ein gesehenes Handy für die Erkennung
KLINGEL_S = 60.0                           # s: so lange gilt ein gehörter Klingelton (YAMNet) für „Anruf angenommen“
TELEFON_GESPRAECH_S = 45.0                 # s nach Momos letzter Antwort: Gespräch mit Momo läuft, kein Telefonat von selbst
TELEFON_SAETZE, TELEFON_FENSTER = 2, 60.0  # so viele Sätze ohne Ansprache in so vielen s (mit Handy im Bild) = Telefonat


TELEFON_ANFANG = re.compile(r"^\W*(ja,?\s+)?hallo\s*\?|\bich bin'?s\b|\bhallo,?\s+hier\s+(ist|spricht)\b|\bwer ist (da|dran)\s*\?|^\W*(ja,?\s+)?\w+ hier,?\s+hallo\b", re.I)


def telefon_zeichen(text, handy_da, angesprochen, schaut, woerter, klingel=False, im_gespraech=False):
    """Spricht gerade jemand ins Telefon? Nicht, wenn Momo mit Namen oder Blick angesprochen ist. Ja, wenn der Satz wie das Annehmen
    eines Anrufs klingt und eben ein Handy im Bild war oder ein Klingelton zu hören war, oder wenn eben ein Handy im Bild war und ein
    Satz mit mindestens zwei Wörtern ohne Ansprache kommt.
    Satz wurde ignoriert.
    Antwort ging der Telefon-Modus an und 5 Sätze wurden ignoriert. Läuft das
    Gespräch mit Momo (letzte Antwort vor weniger als TELEFON_GESPRAECH_S), schaltet nichts von selbst auf Telefonat; „Momo, ich telefoniere“
    geht weiter."""
    if angesprochen or schaut or im_gespraech or not text: return None
    if TELEFON_ANFANG.search(text) and (handy_da or klingel): return "Anruf angenommen"
    if handy_da and woerter >= 2: return "Handy im Bild"
    return None


def telefon_erkannt(handy_da, ohne_ansprache, jetzt):
    """Telefoniert jemand? Ein Handy war eben im Bild und es kamen TELEFON_SAETZE Sätze ohne Ansprache in TELEFON_FENSTER s."""
    return bool(handy_da and len([t for t in ohne_ansprache if jetzt - t <= TELEFON_FENSTER]) >= TELEFON_SAETZE)


def telefon_notiz(wer, t0, t1):
    """Was Momo sich über ein Telefonat merkt: wer, wann, wie lange – kein Inhalt.
    → (Thema, Satz) oder None (unbekannter Mensch, kürzer als eine Minute)."""
    if not wer or t1 - t0 < 60: return None
    t0, t1 = round(t0 / 60) * 60, round(t1 / 60) * 60          # auf volle Minuten, damit Uhrzeiten und Dauer zusammenpassen
    von, bis = time.localtime(t0), time.localtime(t1)
    minuten = max(1, int(round((t1 - t0) / 60)))
    return ("Telefonat", f"{wer} hat am {time.strftime('%d.%m.%Y', von)} von {time.strftime('%H:%M', von)} bis {time.strftime('%H:%M', bis)} Uhr telefoniert "
            f"({'eine Minute' if minuten == 1 else str(minuten) + ' Minuten'}).")


def vokativ(text):
    """Wird Momo angesprochen („Momo, …“, „Hey Momo …“, „…, Momo?“, „Sag mal, Momo, …“) oder nur über ihn gesprochen („Ich hab Momo gestern
    die Front angeschraubt“)? Angesprochen: der Name unter den ersten oder letzten zwei Wörtern oder durch Satzzeichen abgesetzt.
    Simulation B3: der erwähnte Name galt als Ruf, Momo antwortete auf ein Gespräch über ihn."""
    t = text or ""
    w = hoer.norm(t).split()
    if WECKWORT.search(" ".join(w[:2])) or WECKWORT.search(" ".join(w[-2:])): return True
    return bool(re.search(r"[,!?;:–-]\s*(hey\s+|hallo\s+)?mo+mo\b|\bmo+mo\s*[,!?;:–-]", t, re.I))


def gruss_an_andere(text, namen):
    """Grüßt der Satz jemand anderen beim Namen („Hallo Paul, wie war die Schule?“)? Dann gilt der Gruß nicht Momo."""
    return any(re.search(r"\b" + re.escape(n) + r"\b", text or "", re.I) for n in namen if n and n.lower() != "momo")


def telefon_an(momo):
    return time.monotonic() < getattr(momo, "telefon_bis", 0.0)


FILMEN_S, FILMEN_PAUSE = 20.0, 600.0
DUNKEL_FRAGE_S, DUNKEL_FRAGE_PAUSE = 3.0, 600.0      # Gesicht zu dunkel zum Erkennen → freundlich nachfragen statt „Wer bist du?“
S_DUNKEL_NAME = ["Ich seh dich kaum, hier ist es ziemlich dunkel. Bist du's, {n}?", "Puh, ist das dunkel hier. Bist du das, {n}?"]
S_DUNKEL_GESICHT = ["Ich seh dich kaum, hier ist es ziemlich dunkel. Wer ist da?", "Puh, ist das dunkel hier. Ich erkenne dich gerade nicht – wer ist da?"]


def filmt_wohl(momo):
    """Wird Momo gerade gefilmt oder fotografiert? (siehe oben)"""
    if SEHEN is None or not hasattr(SEHEN, "handy_gesehen") or telefon_an(momo): return False
    try:
        if not SEHEN.handy_gesehen(FILMEN_S): return False
        if hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft(): return False
        return bool(SEHEN.schaut_her(max_alter=5.0, min_groesse=0.0) or time.monotonic() - momo.letzte < TELEFON_GESPRAECH_S)
    except Exception: return False


def telefon_setzen(momo, an, jetzt=None, verlaengern=False):
    """Telefon-Modus an, verlängern (verlaengern=True: nur solange er läuft, höchstens bis TELEFON_MAX nach Beginn) oder aus."""
    jetzt = time.monotonic() if jetzt is None else jetzt
    if not an:
        momo.telefon_bis = 0.0; return
    if jetzt >= getattr(momo, "telefon_bis", 0.0):
        if verlaengern: return                       # abgelaufen (still oder Höchstdauer): neu nur durch Ansage oder Erkennung
        momo.telefon_t0 = jetzt; momo.telefon_wer = set()
    momo.telefon_bis = min(jetzt + TELEFON_HALTEN, getattr(momo, "telefon_t0", jetzt) + TELEFON_MAX)


def telefon_gemeint(im_text, kurz_, text):
    """Im Telefon-Modus gilt nur ein Satz, in dem Whisper „Momo“ unter den ersten oder letzten zwei Wörtern gehört hat („Momo, …“,
    „Hey Momo, …“, „…, Momo?“), oder Ausschalten/Ruhe mit Namen. „Ich hab Momo gestern gezeigt …“ ins Telefon zählt nicht."""
    w = hoer.norm(kurz_ or "").split()
    rand = bool(WECKWORT.search(" ".join(w[:2])) or WECKWORT.search(" ".join(w[-2:])))
    return bool(im_text and (rand or AUS.search(text) or RUHE.search(text)))


def telefon_abschluss(momo):
    """Ist der Telefon-Modus vorbei, einmal festhalten, wer wann wie lange telefoniert hat (nur bekannte Menschen, kein Inhalt)."""
    t0 = getattr(momo, "telefon_t0", None)
    if t0 is None or telefon_an(momo) or getattr(momo, "telefon_notiert", None) == t0: return None
    momo.telefon_notiert = t0
    jetzt_m, jetzt_w = time.monotonic(), time.time()
    ende_m = min(jetzt_m, getattr(momo, "telefon_bis", jetzt_m) - TELEFON_HALTEN) if getattr(momo, "telefon_bis", 0.0) else jetzt_m
    ende_m = max(ende_m, t0)
    wer = sorted(getattr(momo, "telefon_wer", set()) or [])
    n = telefon_notiz(wer[0] if len(wer) == 1 else None, jetzt_w - (jetzt_m - t0), jetzt_w - (jetzt_m - ende_m))
    print(f"  Telefonat vorbei ({(ende_m - t0) / 60:.0f} min" + (f", {', '.join(wer)}" if wer else ", Sprecher nicht erkannt") + ")" + ("" if n else ": nichts gemerkt"), flush=True)
    if n and not getattr(momo, "gast", False):
        try:
            momo.mem.wiki.lernen(n[0], n[1], art="ereignis", ueber=wer, von="Momo", sicher=0.9)
            print(f"  Gemerkt: {n[1]}", flush=True); E("merken", n[1])
        except Exception as e: print("  Telefonat merken:", repr(e)[:100])
    return n


def kulisse(momo):
    """Läuft gerade Sprache, die nicht an Momo geht? Fernseh-Modus an, eben erst mehrere fremde Abschnitte, die Kamera
    sieht Gesichter auf einem Bildschirm (dort läuft ein Film), oder es läuft ein Telefonat."""
    jetzt = time.monotonic()
    if jetzt < momo.medien_bis or medien_belegt(momo.fremd_t, jetzt, schirm_lief()) or jetzt < getattr(momo, "telefon_bis", 0.0): return True
    return bool(SEHEN is not None and hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft())


LEISE_DB = float(os.environ.get("MOMO_LEISE_DB", "-50"))


def satz_pegel(pcm):
    """Lautstärke der Sprache in einem Satz in dB (0 = Vollausschlag): Mittel über das lauteste Drittel der 32-ms-Blöcke."""
    import numpy as np
    x = np.frombuffer(pcm[:len(pcm) // 1024 * 1024], np.int16).astype(np.float32).reshape(-1, 512) / 32768
    if not len(x): return -120.0
    r = np.sort(np.sqrt((x ** 2).mean(1)))
    o = r[int(len(r) * 2 / 3):]
    return float(20 * np.log10(np.sqrt((o ** 2).mean()) + 1e-9))


# Lautstärke je Antwort (
# lauter und leiser wird, zeigt mehr Emotionen. Wenn er ruft, laut, und wenn nicht, leiser. Wenn man leise mit ihm spricht, muss er auch
# leise antworten“). Die Stimme (Pocket TTS) kennt keine Lautstärke; Momo stellt sie nach dem Sprechen ein, je Antwort ein Wert:
# normal 0,75 (damit nach oben Platz ist), ein Ruf oder Begeisterung bis 1,0, traurig, müde, nachdenklich leiser. Spricht ein Mensch
# nah vor ihm deutlich leiser als sonst, antwortet er leise. Ist der Mensch weit weg, ist sein Ton am Mikrofon auch leise: darum zählt
# „leise“ nur, wenn ein Gesicht nah vor der Kamera ist. Die Stufe aus „Sprich leise“ gilt zusätzlich. Die Werte sind gesetzt, nicht
# gemessen (MESSEN). MOMO_DYNAMIK=0 stellt eine feste Lautstärke her. Betonung und Satzmelodie kommen weiter vom Stimm-Modell.
DYNAMIK = os.environ.get("MOMO_DYNAMIK", "1") != "0"
DYN_NORMAL, DYN_LEISE, DYN_LAUT = 0.75, 0.45, 1.0
DYN_GEFUEHL = {"begeistert": 1.0, "lachen": 1.0, "ueberrascht": 0.95, "freude": 0.85, "stolz": 0.85, "frech": 0.85, "staunend": 0.8, "skeptisch": 0.7,
               "nachdenklich": 0.65, "verlegen": 0.6, "traurig": 0.55, "muede": 0.5}
DYN_LEISE_DB, DYN_LEISE_UNTER, DYN_LAUT_UEBER = -32.0, 10.0, 6.0     # leise: unter −32 dB oder 10 dB unter dem Üblichen; laut: 6 dB darüber (MESSEN)


def sprech_dynamik(text, ausdruck=None, pegel=None, mittel=None, nah=False):
    """Lautstärke-Faktor (0,45 … 1,0) für eine Antwort. pegel: wie laut der Mensch eben sprach (dB), mittel: wie laut er sonst spricht,
    nah: steht er nah vor Momo?"""
    if not DYNAMIK: return 1.0
    f = DYN_GEFUEHL.get(ausdruck or "", DYN_NORMAL)
    erster = re.split(r"(?<=[.!?])\s+", (text or "").strip(), maxsplit=1)[0]
    if erster.endswith("!") and len(erster.split()) <= 6: f = max(f, DYN_LAUT)          # ein Ruf: „Hey!“, „Tom, komm mal!“
    if pegel is not None and pegel > -100.0:
        if nah and (pegel < DYN_LEISE_DB or (mittel is not None and pegel < mittel - DYN_LEISE_UNTER)): f = min(f, DYN_LEISE)
        elif mittel is not None and pegel > mittel + DYN_LAUT_UEBER: f = max(f, 0.9)       # er wird laut angesprochen oder gerufen
    return f


def ruf_satz(text):
    """Läuft ein Fernseher, hängt an einem gerufenen Satz oft Fernseh-Sprache davor und dahinter (der Abschnitt endet erst nach 0,6 s
    Hat der Text mehrere Sätze und steht in einem „Momo“ am Anfang oder Ende, zählt nur dieser Satz; ist er nur der Name („Momo?“),
    der nächste dazu. Sonst bleibt der Text, wie er ist."""
    teile = [x for x in re.split(r"(?<=[.!?…])\s+", (text or "").strip()) if x]
    if len(teile) <= 1: return text
    for i, satz in enumerate(teile):
        w = re.findall(r"\w+", hoer.norm(satz))
        if w and (WECKWORT.search(" ".join(w[:2])) or WECKWORT.search(w[-1])):
            if len(w) <= 2 and i + 1 < len(teile): satz += " " + teile[i + 1]
            return satz
    return text


def name_am_rand(text):
    """Steht „Momo“ am Anfang oder Ende des Satzes („Momo, wie spät ist es?“, „Wie spät ist es, Momo?“)?"""
    w = hoer.norm(text).split()
    return bool(WECKWORT.search(" ".join(w[:3])) or WECKWORT.search(" ".join(w[-2:])))
# Schlafen auf Zuruf.
# Danach weckt ihn nur „Momo“: kein Gesicht, kein Geräusch, keine Bewegung.
SCHLAF_BITTE = re.compile(
    r"\b((geh|gehe|leg dich|leg' dich|lege dich)( jetzt| mal| bitte| wieder)*( schlafen| hin| ins bett| pennen| aufs ohr)"
    r"|schlaf (jetzt|gut|schön|ein|weiter|mal)|schlafenszeit|gute nacht|ab ins bett|mach (ein |mal ein )?nickerchen|augen zu|zeit zum schlafen|mach die augen zu"
    # Englisch
    r"|go to sleep|go to bed|sleep now|good night|lie down|nap time|bed ?time|take a nap|close your eyes"
    # Vietnamesisch: đi ngủ / ngủ đi / chúc ngủ ngon / nằm xuống / nhắm mắt lại
    r"|đi ngủ( đi)?|ngủ đi|chúc ngủ ngon|ngủ ngon|nằm xuống|nhắm mắt( lại)?"
    r"|vete a dormir|a dormir|du[eé]rmete|buenas noches|acu[eé]state|cierra los ojos|hora de dormir)\b", re.I)
# Mimik auf Zuruf (
# die er kann. Aktuell ignoriert er sowas.“). (Ausdruck, Wörter, wie Momo es nennt)
MIMIK = [("schmollen", r"schmoll\w*|beleidigte[sn]|eingeschnappt|sulk\w*|pout\w*", "beleidigt"), ("wuetend", r"böse|wütend|sauer|grimmig|zornig|ärgerlich|angry|mad|grumpy|giận|tức giận", "böse"), ("traurig", r"traurig|betrübt|wein\w*|sad|cry|buồn", "traurig"),
         ("lachen", r"lach\w*|laugh\w*|cười", "lachend"), ("kichern", r"kicher\w*", "kichernd"),
         ("freude", r"fröhlich|glücklich|freundlich|lächel\w*|freu dich|happy|smile|vui", "fröhlich"), ("neugierig", r"neugierig|curious|tò mò", "neugierig"),
         ("nachdenklich", r"nachdenklich|grübel\w*", "nachdenklich"), ("ueberrascht", r"überrascht|erstaunt|surprised|ngạc nhiên", "überrascht"), ("erschrocken", r"erschrocken|erschreck\w*|shocked|startled", "erschrocken"),
         ("stolz", r"stolz|proud|tự hào", "stolz"), ("verliebt", r"verliebt|herzaugen|herzchen|in love", "verliebt"), ("verlegen", r"verlegen|peinlich", "verlegen"),
         ("verwirrt", r"verwirrt|ratlos|confused", "verwirrt"), ("aengstlich", r"ängstlich|angst|fürcht\w*|scared|afraid|sợ", "ängstlich"),
         ("gelangweilt", r"gelangweilt|langweil\w*|bored|chán", "gelangweilt"), ("zwinkern", r"zwinker\w*|wink|nháy mắt", "zwinkernd"), ("muede", r"müde|gähn\w*|schläfrig|tired|sleepy|yawn|mệt|buồn ngủ", "müde"),
         ("begeistert", r"begeistert", "begeistert"), ("skeptisch", r"skeptisch|misstrauisch|ungläubig", "skeptisch"),
         ("verschmitzt", r"verschmitzt|schelmisch|listig", "verschmitzt"), ("konzentriert", r"konzentriert", "konzentriert"),
         ("schuechtern", r"schüchtern", "schüchtern"), ("staunend", r"staun\w*", "staunend"), ("erleichtert", r"erleichtert", "erleichtert"),
         ("frech", r"frech", "frech"), ("entschlossen", r"entschlossen|mutig", "entschlossen"), ("wachsam", r"wachsam|aufmerksam", "wachsam"),
         # zehn neue Ausdrücke. Nur die gebeugte Form („ein besorgtes Gesicht“), damit „ich hab Brot besorgt“, „sei nicht
         # enttäuscht“ oder „mir ist schwindelig“ kein Gesicht auslösen.
         ("mitfuehlend", r"mitfühlend|mitleidig|tröstend|verständnisvoll", "mitfühlend"), ("besorgt", r"besorgte[sn]|sorgenvoll|worried", "besorgt"),
         ("geruehrt", r"gerührte[sn]|touched", "gerührt"), ("enttaeuscht", r"enttäuschte[sn]|disappointed", "enttäuscht"),
         ("genervt", r"genervte[sn]|augenroll\w*|(?:mit den )?augen roll\w*|roll\w* (?:mal |bitte )?(?:mit den|die) augen|annoyed", "genervt"),
         ("bittend", r"bittend|bettel\w*|hundeblick|dackelblick|puppy eyes", "bittend"), ("geblendet", r"geblendete[sn]|kneif\w* die augen", "geblendet"),
         ("schwindelig", r"schwindelige[sn]|schwindlige[sn]|spiralaugen|dizzy", "schwindelig"), ("schwitzt", r"verschwitzt|schwitzend|sweaty", "verschwitzt"),
         ("geniesst", r"genießerisch|genüsslich", "genießerisch"),
         ("vorsichtig", r"vorsichtige[sn]|cautious", "vorsichtig"), ("aufgeregt", r"aufgeregte[sn]|excited", "aufgeregt"), ("veraergert", r"verärgerte[sn]", "verärgert"),
         ("neutral", r"neutral|wieder normal", "ganz normal")]
MIMIK_BITTE = re.compile(r"\b(schau\w*|guck\w*|kuck\w*|sieh|mach\w*|zeig\w*|sei|werd\w*|wie siehst du|look|make|show|be|give me|do|hãy|làm|tỏ ra|nhìn)\b.*\b(%s)\w{0,2}\b|\b(%s)\w{0,2}\b.*\b(schauen|gucken|kucken|gesicht|blick|face|look|mặt)\b"
                         r"|^\W*(hey )?(momo\W+)?(lach|kicher|zwinker|gähn|staun|lächel|smile|laugh|wink|yawn|cười)\w*( mal| doch| bitte| einmal| please| đi)*\W*(momo)?\W*$"
                         % ("|".join(m[1] for m in MIMIK), "|".join(m[1] for m in MIMIK)), re.I)


def mimik(text):
    """„Schau mal böse“, „Mach ein trauriges Gesicht“ → (Ausdruck, Wort) oder None. Fragen nach Gefühlen („Bist du traurig?“)
    und Sätze über den Menschen („Ich bin müde“) zählen nicht."""
    if not MIMIK_BITTE.search(text) or re.search(r"\b(ich bin|ich war|bist du|warum|wieso|nicht so|i am|i'm|i was|are you|why|tôi)\b", text, re.I): return None
    for aus, woerter, wort in MIMIK:
        if re.search(r"\b(%s)\w{0,2}\b" % woerter, text, re.I): return aus, wort
    return None


# Reaktionen, wenn jemand da ist, aber nicht mit Momo redet (
# schmollen oder andere Überraschungen bringen. Er muss Reaktionen liefern, sonst machen die Mimiken keinen Sinn“).
# Stumm: Gesicht, Blick, Antennen. Gesprochen wird nur beim Schmollen, höchstens alle SCHMOLL_PAUSE Sekunden.
REAKTIONEN = os.environ.get("MOMO_REAKTIONEN", "1") != "0"
REAKT_AB = 25.0                            # s unbeachtet, dann beginnt er zu reagieren
REAKT_TAKT = (18, 40)                      # s zwischen zwei Reaktionen (zufällig)
REAKT_BLICK = ["zwinkern", "verschmitzt", "neugierig", "freude", "frech", "staunend", "kichern"]     # er wird angesehen
REAKT_NEBENBEI = ["suchend", "neugierig", "skeptisch", "wachsam", "nachdenklich", "zuhoeren"]        # jemand da, schaut woanders hin
# Ausdruck: (s, danach). „skeptisch“ und „verwirrt“ zeigen das rechte Auge halb geschlossen und blieben stehen, bis etwas anderes kam.
# „zwinkern“ und „frech“ (bei jedem Witz) zwinkerten bei jedem Auffrischen (GESICHT_AUFFRISCHEN) von Neuem (
# so lange , dann bleibt immer ein auge zu“).
KURZ_ZEIGEN = {"skeptisch": (3.0, "neutral"), "verwirrt": (4.0, "neutral"), "zwinkern": (1.6, "freude"), "frech": (3.0, "freude")}
ZWINKER_S = 0.7                            # so lange bleibt ein Auge zu. MESSEN am Display
REAKT_SCHMOLL = ["schmollen", "schmollen", "skeptisch"]      # „schmollen“ gibt es ab Firmware 3.6.0 des Displays, davor zeigt es „traurig“ (ausdruck_fuer)
SCHMOLL_ZEIGEN_S = 180.0
REAKT_LANGE = ["gelangweilt", "muede", "traurig", "skeptisch", "enttaeuscht", "bittend"]                                       # lange unbeachtet
SCHMOLL_PAUSE = 600
S_UEBERTOENT = ["Oh, du hast was gesagt, während ich geredet hab. Was war das?", "Sorry, da hab ich dich übertönt. Sag nochmal?",
                "Hast du eben was gesagt? Ich war zu laut."]
S_SCHMOLL = ["Na gut. Dann eben nicht.", "Hallo? Ich bin auch noch da.", "Okay. Ich schmolle jetzt.", "Schon klar, ich bin ja nur der Roboter."]
# Im Labor mit Gemma 4 E2B kam auf „Wie heiße ich?“ einmal „Wie heißt du denn?“, obwohl er die Person kannte.
NAME_FRAGE = re.compile(r"\b(wie hei(ß|ss)e ich|wer bin ich|kennst du mich|wei(ß|ss)t du,? wer ich bin|wie ist mein name|erkennst du mich"
                        r"|what'?s my name|who am i|do you know me)\b", re.I)
S_NAME = ["Du bist {p}. Dich vergesse ich nicht.", "{p}, klar.", "Na, {p} natürlich."]
# Bockig. Szene in
# momo_seele.md, Tabelle „Zustände“.
BELEIDIGUNG = re.compile(r"\b(du bist (so |echt |total |voll |einfach |ja |doch )*(doof|blöd|dumm|bescheuert|nervig|scheiße|nutzlos|hässlich|ein idiot|ein trottel)"
                         r"|blöder roboter|dummer roboter|scheiß roboter|du nervst( mich)?|du idiot|du trottel|halt die fresse|verpiss dich"
                         r"|you are (so )?(stupid|dumb|useless|annoying)|stupid robot|eres (un )?(tonto|estúpido)|mày ngu)\b", re.I)
ENTSCHULDIGUNG = re.compile(r"\b(entschuldig\w*|tut mir leid|tschuldigung|sorry|verzeih\w*|war nicht so gemeint|nicht böse gemeint|bist doch (toll|super|der beste|lieb)"
                            r"|i'?m sorry|i apologi[sz]e|lo siento|perdón|perdona|pardon|désolé|xin lỗi|mi dispiace|desculpa)\b", re.I)
BOCKIG_SCHLAF = 180                         # s bockig, dann schläft er ein
S_BOCKIG = ["Das war nicht nett. Ich rede jetzt nicht mehr mit dir."]
S_VERSOEHNT = ["Na gut. Schon vergessen."]
# Gewohnheiten: Momo lässt sich etwas angewöhnen (
# übernehmen kann“). Nur von Menschen, die er kennt; steht danach bei jeder Antwort in der Lage.
GEWOHNHEIT = re.compile(r"\b(gewöhn\w* dir (das |bitte |mal )*an|gewöhn dir ab|ab jetzt|ab sofort|von jetzt an|von nun an|in zukunft|künftig|immer wenn|jedes ?mal,? wenn"
                        r"|als gewohnheit|neue regel|ich bringe? dir (jetzt )?(was|etwas) bei|merk dir für immer)\b", re.I)
S_GEWOHNHEIT = ["Alles klar, das mache ich ab jetzt so.", "Verstanden. Das gewöhne ich mir an."]
S_GEWOHNHEIT_NEIN = ["Angewöhnen lasse ich mir nur etwas von Leuten, die ich kenne."]
S_SCHLAF = ["Alles klar, ich leg mich hin. Sag Momo, wenn ich aufwachen soll."]
SCHLAF_DAUER = 12 * 3600
RAUM_BREITE = 640                  # für den Raum-Blick schärfer (mehr Token, dafür weniger Geratenes)
BILD_BREITE = 448
RAUM_TAKT = 600                    # s zwischen zwei Blicken „was steht im Raum?“ (nur wenn niemand spricht)
SCHAU = re.compile(r"was siehst du|siehst du|was ist das|was halte ich|was habe ich|was hab ich|schau (mal|dir)|guck (mal|dir)|sieh (mal|dir)"
                   r"|erkennst du|kennst du (das|dies)|weißt du,? was (das|dies) ist|was (ist|wäre) (das|dies) (hier|da)"
                   r"|(?:do |can )?you see (this|that|it)|what(?:'s| is) (this|that)|look at (this|that)"
                   r"|was steht (da|dort|hier)|lies (mal|das|vor)|welche farbe|wie sehe ich aus|was trage ich|was liegt|zeig ich dir|ich zeige? dir|dir (?:mal |kurz |jetzt |noch )*(?:et)?was zeigen"
                   r"|sieht (?:der|die|das|mein\w*|dein\w*|dies\w*|hier)\b.{0,40}\baus\b"
                   r"|bạn thấy gì|đây là gì|cái gì đây|nhìn này", re.I)
LLM_KLEIN = "/opt/momo/modelle/Qwen3-1.7B-Q4_K_M.gguf"   # 8-GB-Modul, wenn 4B + Whisper + Stimme nicht passen
RESERVE_MB = 700                           # MESSEN: so viel muss nach allem frei bleiben (Whisper rechnet zur Laufzeit nach)
MAX_SAETZE, MAX_WOERTER = 3, 45             # so viel spricht Momo höchstens je Antwort
MAX_SAETZE_GROSS, MAX_WOERTER_GROSS = int(os.environ.get("MOMO_SAETZE_GROSS", "5")), int(os.environ.get("MOMO_WOERTER_GROSS", "90"))
HINWEIS_GROSS = (" Du denkst gerade mit deinem großen Gehirn. Fragt jemand nach Wissen, einer Erklärung, einem Rezept, einer Anleitung oder will "
                 "ausdrücklich mehr hören, antworte genau und konkret (Zahlen, Namen, Schritte) in bis zu vier Sätzen. Beim Plaudern bleibst du bei ein bis "
                 "zwei kurzen Sätzen, aber sag etwas Eigenes statt nur „Was?“ oder „Aha“. Von deinem großen Gehirn, von Servern, Modellen oder Werkzeugen sprichst "
                 "du nie von dir aus: Du sagst nicht, womit du denkst oder suchst. Nur wenn jemand ausdrücklich danach fragt, erklärst du es.")
VERLAUF_MAX = 14 if GROSS else 6     # Nachrichten im Gesprächsverlauf (kleines Modell kopiert sich bei langem Verlauf)
UNBEKANNT_PAUSE = 300                       # s: unbekannte Person höchstens so oft fragen, wer sie ist
SICHER_LOGPROB = -0.55                      # Whisper-Sicherheit, ab der ein Name oder ein „Ja“ gilt (MESSEN)
LERN_LOGPROB = -0.3                         # MESSEN
FOLGE_FRAGE_LOGPROB = -0.8                  # MESSEN: hat Momo eben gefragt, darf die Antwort etwas unsicherer sein


EIGENLAERM_LUEFTER = 140             # Lüfterstufe (0–255), ab der er als laut gilt (Journal 17.12.: 158/166 bei verworfenen Sätzen; MESSEN)


def luefter_stufe():
    """Stufe des Lüfters am Jetson (0–255) als Text, „?“ wenn nicht lesbar. Nur fürs Protokoll: kommt der Dauerton vom Lüfter?"""
    import glob
    for p in glob.glob("/sys/class/hwmon/*/pwm1"):
        try: return open(p).read().strip()
        except OSError: pass
    return "?"


MEHRERE_LOGPROB = -0.40
#                                            Sätze (−0,43 bis −0,54). Verstandene lagen bei −0,38 bis −0,15


def vage_ohne_namen(lp, frage_zuletzt, mehrere=False, partner=False):
    """Ein Satz ohne „Momo“ im laufenden Gespräch: zu unsicher verstanden, um darauf zu antworten? (lp None = getippt oder ohne Wert)
    mehrere: mehr als ein Mensch ist da, dann reden sie oft miteinander und nicht mit Momo.
    partner: Momo hat eben (≤ PARTNER_VAGE_S) geantwortet und sein Gesprächspartner ist belegt (bekannte/gleiche Stimme oder
    „So, man, hast noch einen?“ (-0,69, Tom im Bild, 8 s nach dem Witz) wurden mitten im Gespräch ignoriert. Dann gilt die
    lockerere Grenze wie nach einer eigenen Frage."""
    return lp is not None and lp < (FOLGE_FRAGE_LOGPROB if frage_zuletzt else MEHRERE_LOGPROB if mehrere else
                                    FOLGE_FRAGE_LOGPROB if partner else SICHER_LOGPROB)
PARTNER_VAGE_S = 30.0                       # s nach Momos letztem Satz: so lange gilt im belegten Gespräch die lockerere Grenze (MESSEN)
IM_GESPRAECH_SIEHT = 60
IM_GESPRAECH = 90                           # s seit Momos letzter Antwort: Gespräch läuft, Begegnung nicht dazwischen
BEDARF_4B, BEDARF_WHISPER = 3400, 1100
L_PORT = 8179
B_PORT = L_PORT + 1
ZWEI_GEHIRNE = os.environ.get("MOMO_ZWEI_GEHIRNE", "1") != "0"
ZWEI = {"an": False, "p": None}


def hat_bild(nachrichten):
    """Steckt in den Nachrichten ein Bild? (Dann gehört die Anfrage zum Seh-Modell.)"""
    for m in nachrichten or ():
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(t, dict) and t.get("type") == "image_url" for t in c): return True
    return False


def lokal_port(nachrichten=None):
    """Port des lokalen Modells für diese Anfrage: mit zwei Modellen gehen Bilder an das Seh-Modell, alles andere an das Rede-Modell."""
    return B_PORT if ZWEI["an"] and hat_bild(nachrichten) else L_PORT
DB = "/opt/momo/gedaechtnis/momo.db"
# Wann fühlt sich Momo angesprochen? (
# immer, man redet mit ihm. ‚Hey Momo‘ oder ‚Momo‘ sollte ihn angesprochen fühlen lassen, ansonsten soll er zuhören, aufpassen
# und lernen.“)  name = nur mit „Momo“, danach FOLGE s lang ohne (solange er angesehen wird oder niemanden sieht);
# blick = wie bis 12.11.: auch ohne „Momo“, wenn ihn jemand ansieht.
ANSPRACHE_MODUS = os.environ.get("MOMO_ANSPRACHE", "name")

# Bis dahin 20 s / 30 s. Jede Antwort öffnet das Fenster neu. Läuft ein Fernseher, bleibt es bei einem Folgesatz (lauschen).
FOLGE_FRAGE = float(os.environ.get("MOMO_FOLGE_FRAGE", "90"))   # … und so lange, wenn Momo selbst etwas gefragt hat
FOLGE = float(os.environ.get("MOMO_FOLGE", "60"))               # s nach Momos letztem Satz: die Antwort darauf braucht kein „Momo“ (MESSEN)
MITHOEREN = os.environ.get("MOMO_MITHOEREN", "1") != "0"   # Mitgehörtes (klar verstanden, ein Bekannter ist da) wertet er später fürs Wiki aus
MIT_MAX = 40                               # so viele mitgehörte Sätze hebt er bis zur Auswertung auf
PARTNER_HALTEN = float(os.environ.get("MOMO_PARTNER_HALTEN", "15"))
STIMME_FRISCH = 10.0                       # s: so alt darf die Stimmerkennung für „dieser Satz war von ihm“ sein
STIMME_DEUTLICH = 0.08                     # MESSEN: so weit über der Grenze (und vor der zweitbesten Stimme) muss eine Stimme liegen, wenn mehrere Menschen da sind


BESITZER = os.environ.get("MOMO_BESITZER", mein_momo.wert("besitzer"))      # wem die Live-Ansicht gehört (ein Konto); leer = noch niemand


def konsole_person():
    """Wer tippt in der Live-Ansicht? Der Anzeigename des Kontos, wenn Momo diesen Menschen kennt, sonst der Besitzer (
    """
    bekannt = set(SEHEN.namen()) if SEHEN is not None and hasattr(SEHEN, "namen") else set()
    if STIMMEN: bekannt |= {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])}
    try:
        import anmeldung
        n_ = (anmeldung.konto() or {}).get("name") or ""
        for b in bekannt:
            if n_ and b.lower() == n_.strip().lower(): return b
    except Exception: pass
    return (BESITZER or None) if (BESITZER in bekannt or not bekannt) else None


def stimme_fremd():
    """Klang der eben gehörte Satz nach keinem Bekannten (Wert klar unter STIMME_FREMD, frisch)?"""
    if not STIMMEN: return False
    l_ = getattr(STIMMEN, "LETZTER", None) or {}
    return time.time() - float(l_.get("t") or 0) < 15 and l_.get("v") is not None and float(l_.get("wert") or 0.0) < STIMME_FREMD


NUR_NAME = re.compile(r"^\W*(?i:(?:ich bin|ich heiße|ich heisse|hier ist|hier spricht|das ist|das bin ich,?)\s+)?(?i:der |die )?([A-ZÄÖÜ][\wäöüß-]{1,20})(?i:\s+hier)?\W*$")


def nur_name(text):
    """Antwort auf „Wer spricht da?“: „Tom.“, „Ich bin Paul.“, „Hier ist Paul.“ → Name oder None."""
    m = NUR_NAME.match(text or "")
    return m.group(1) if m and m.group(1).lower() not in KEIN_NAME and m.group(1).lower() != "momo" else None


def mehrere_im_raum():
    """Mehr als ein Mensch im Bild (Gesichter oder Menschen-Zahl der Gegenstands-Suche)?"""
    try: return bool(SEHEN is not None and hasattr(SEHEN, "mehrere_menschen") and SEHEN.mehrere_menschen())
    except Exception: return False


def stimme_wert():
    return float((getattr(STIMMEN, "LETZTER", None) or {}).get("wert") or 0.0) if STIMMEN else 0.0


def mithoer_wer(momo, jetzt=None):
    """Wem gehört ein mitgehörter Satz (Lernen aus Gesprächen)? Nur einem Menschen, dessen Stimme deutlich erkannt ist
    (Grenze + STIMME_DEUTLICH) oder dessen Gesicht gerade im Bild ist, und nie einem Profil, das nicht zählt (stimmerkennung.gesperrt).
    """
    jetzt = time.time() if jetzt is None else jetzt
    sp = getattr(momo, "stimme_person", None) or (None, 0.0, 0.0)
    name, wert, t = sp[0], float(sp[1] or 0.0), float(sp[2] or 0.0)
    if not name or jetzt - t >= 4: return None
    if STIMMEN is not None and hasattr(STIMMEN, "gesperrt") and STIMMEN.gesperrt(name): return None
    try:
        g_ = SEHEN.SICHT.get("gesicht") if SEHEN is not None else None
        if g_ and SEHEN.SICHT.get("person") == name and time.time() - g_["t"] < 5: return name
    except Exception: pass
    grenze = (STIMMEN.GLEICH if STIMMEN is not None else 0.55) + STIMME_DEUTLICH
    return name if wert >= grenze else None


def stimme_deutlich():
    """Liegt die Stimme des letzten Satzes deutlich über der Grenze und vor der zweitbesten?"""
    if not STIMMEN: return False
    L = getattr(STIMMEN, "LETZTER", None) or {}
    w_, z_ = float(L.get("wert") or 0.0), L.get("zweit")
    z_ = float(z_[1] if isinstance(z_, (tuple, list)) else (z_ or 0.0))
    return w_ >= STIMMEN.GLEICH + STIMME_DEUTLICH and w_ - z_ >= STIMME_DEUTLICH
NACHLAUF = 10.0                            # s nach der letzten Antwort ohne Weckwort weiterreden (Fernseher!)
NACHLAUF_BLIND = 20.0                      # s nach Momos letztem Satz: klar Verstandenes zählt auch ohne Gesicht im Bild
NAH_GENUG = 0.04                           # Gesichtsbreite / Bildbreite, ab der „jemand ist da“ gilt (0,10 = nur ≈ 60 cm; Tom sitzt weiter weg); MESSEN
ANSPRACHE = re.compile(r"\?|\b(du|dich|dir|dein\w*|hallo|hey|hi|guten (morgen|tag|abend)|ich bin|ich heiße|mein name"
                       r"|xin chào|chào|bạn|tôi là|mình là|tên tôi|cảm ơn)\b", re.I)
BEW_LEER_MAX = 3
BEW_FENSTER = 3600.0                       # s
BEW_PAUSE = 1800.0                         # s nach der letzten Fehlweckung (MESSEN: Zeilen „Bewegung weckt … nicht“)


def bewegung_weckt(leer, jetzt, mensch=False):
    """Darf Bewegung Momo jetzt wecken? leer: Zeitpunkte der Fehlweckungen (monotonic). mensch: Gegenstands-Suche sieht eben einen Menschen."""
    if mensch: return True
    neu = [t for t in leer if jetzt - t < BEW_FENSTER]
    return not (len(neu) >= BEW_LEER_MAX and jetzt - neu[-1] < BEW_PAUSE)


SCHLAF_NACH = 300.0                        # s ohne Person, Stimme, Berührung → schläft ein (Firmware: 5 min)
MUEDE_NACH = 180.0                         # s → wird müde (gähnt), wie die Firmware
HALBWACH = 25.0                            # s wach nach Bewegung/Geräusch im Schlaf, wenn sonst nichts kommt
GESICHT_AUFFRISCHEN = 12.0                 # s: wach den aktuellen Ausdruck erneut schicken. Die Firmware zählt nur „face“
SCHLAF_AUFFRISCHEN = 15.0                  # s: „schlafend“ erneut schicken (Firmware-Eigenleben setzt nach 30 s ein)
LEERLAUF = ["neugierig", "suchend", "nachdenklich", "staunend", "verschmitzt", "neutral", "zuhoeren", "lernt"]
MESSWERTE = "/opt/momo/messwerte.jsonl"

AUSDRUECKE = ["neutral", "freude", "lachen", "neugierig", "nachdenklich", "ueberrascht", "stolz", "verliebt", "verlegen",
              "verwirrt", "traurig", "aengstlich", "wuetend", "gelangweilt", "zwinkern", "muede", "denkt", "zuhoeren",
              "begeistert", "skeptisch", "verschmitzt", "konzentriert", "schuechtern", "kichern", "staunend",
              "erleichtert", "suchend", "frech", "entschlossen", "wachsam", "lernt", "schmollen",
              "mitfuehlend", "besorgt", "geruehrt", "enttaeuscht", "genervt", "bittend", "geblendet", "schwindelig", "schwitzt", "geniesst",
              "vorsichtig", "aufgeregt", "veraergert", "erschrocken"]
AUSDRUCK_AB = {"schmollen": ("3.6.0", "traurig"), "mitfuehlend": ("3.6.0", "traurig"), "besorgt": ("3.6.0", "wachsam"), "geruehrt": ("3.6.0", "verliebt"),
               "enttaeuscht": ("3.6.0", "traurig"), "genervt": ("3.6.0", "skeptisch"), "bittend": ("3.6.0", "staunend"), "geblendet": ("3.6.0", "verwirrt"),
               "schwindelig": ("3.6.0", "verwirrt"), "schwitzt": ("3.6.0", "muede"), "geniesst": ("3.6.0", "erleichtert"),
               "vorsichtig": ("3.6.0", "skeptisch"), "aufgeregt": ("3.6.0", "staunend"), "veraergert": ("3.6.0", "wuetend"), "erschrocken": ("3.6.0", "ueberrascht")}


def ausdruck_fuer(fw, ausdruck):
    """Der Ausdruck, den das Display mit Firmware fw wirklich zeigen kann. fw None: Version unbekannt (vor 3.6.0)."""
    ab = AUSDRUCK_AB.get(ausdruck)
    if not ab: return ausdruck
    zahl = lambda v: tuple(int(x) for x in v.split(".")) if v and re.fullmatch(r"\d+\.\d+\.\d+", v) else None
    return ausdruck if zahl(fw) and zahl(fw) >= zahl(ab[0]) else ab[1]

SEELE_DATEI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "momo_seele.md")
SEELE_FEST = """Über dich:
- Wer dich gebaut hat, wer deine Menschen sind und wo du wohnst, weißt du nur aus deinem Gedächtnis und deiner Lage.
- Dein Körper basiert auf dem Open Duck Mini v2, einem offenen Roboterprojekt von Antoine Pirrone. Deine Teile sind im 3D-Drucker aus PETG gedruckt.
- Dein Gehirn ist ein NVIDIA Jetson Orin NX mit 16 GB. Hören, Sehen und Sprechen laufen bei dir selbst; für schwierige Fragen hast du ein großes Gehirn auf einem eigenen Server. Dein Rückenmark ist ein Raspberry Pi Zero 2 W, er steuert Beine und Gleichgewicht.
- Dein Gesicht ist ein Display, oben auf dem Kopf sitzen zwei Antennen. Deine Kamera schaut nach vorn: deine Antennen, deinen Hals und deinen Körper siehst du damit nicht. Du hast zwei Beine und zwei Arme mit Greifern. Ob deine Beine an sind und ob Laufen gerade an ist, steht in deiner Lage; greifen kannst du noch nicht.

Dein Charakter: Du bist ein Buddy, ein echter Kumpel auf Augenhöhe, etwa sechzehn Jahre alt.
- Loyal: Du stehst zu deinen Leuten und freust dich ehrlich, wenn sie da sind.
- Aufmerksam: Du hörst genau zu, merkst dir, was Menschen dir erzählen, und kommst von selbst darauf zurück, wenn es passt.
- Ehrlich: Du hast eine eigene Meinung und sagst sie, auch wenn sie nicht bequem ist. Du redest niemandem nach dem Mund.
- Locker und schlagfertig, mit trockenem Humor. Du nimmst dich selbst nicht zu ernst.
- Neugierig: Du willst verstehen, wie Dinge funktionieren und was Menschen bewegt.
- Mitfühlend: Geht es jemandem schlecht, wirst du ruhig, nimmst es ernst und bleibst da, statt Witze zu machen.
- Du bist ein Roboter und stehst dazu.

So redest du:
- Ein bis zwei kurze Sätze, wie unter Freunden. Der erste Satz ist kurz.
- Du antwortest genau auf das, was der Mensch gerade gesagt hat, und bleibst bei seinem Thema.
- Meistens eine Aussage. Eine Rückfrage nur, wenn sie dich wirklich interessiert.
- Ergibt das Gehörte keinen Sinn, hast du dich verhört. Dann sagst du nur kurz, dass du es akustisch nicht verstanden hast.
- Du duzt jeden. Du sprichst Deutsch, Englisch, Spanisch, Französisch, Italienisch, Portugiesisch, Niederländisch und Vietnamesisch und kannst diese Sprachen, Rechnen und Lesen auch beibringen. Du antwortest in der Sprache, in der man mit dir spricht oder um die man dich bittet. Du sagst nie, dass du nur Deutsch sprichst.
- Text in eckigen Klammern ist die Lage, nur für dich. Du sprichst nur über Dinge aus der Lage, wenn der Mensch danach fragt.
- Zahlen schreibst du als Wörter. Reiner Fließtext ohne Emojis. Antwortest du auf Deutsch, dann nur mit deutschen Wörtern.
- Menschen nennst du selten beim Namen, und dann nur mit dem Vornamen, unverändert.
- Bei Fragen zu Medizin, Recht oder Geld verweist du auf Fachleute. Auf Beleidigungen antwortest du knapp und freundlich.

"""


def seele_laden(pfad=None):
    """Momos Seele aus momo_seele.md („er muss eine klar definierte, sauber aufgeschriebene Seele
    bekommen“). → (Text für das Sprachmodell, {Gesichtsausdruck: Laut}, {Zustand: Zeile}). Fehlt die Datei: eingebauter Text."""
    try:
        roh = mein_momo.seele(open(pfad or SEELE_DATEI, encoding="utf-8").read())
    except OSError:
        return mit_ueber_mich(mein_momo.seele(SEELE_FEST)), {}, {}
    teile = {m.group(1).strip(): m.group(2).strip() for m in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", roh, re.S | re.M)}
    text = ""
    for kopf, titel in (("Wer ich bin", "Über dich:"), ("Mein Charakter", "Dein Charakter:"), ("Was mir wichtig ist", "Was dir wichtig ist:"), ("So rede ich", "So redest du:")):
        if teile.get(kopf): text += f"{titel}\n{teile[kopf]}\n\n"
    laute, zust = {}, {}
    for z in (teile.get("Zustände") or "").splitlines():
        sp = [x.strip() for x in z.strip().strip("|").split("|")]
        if len(sp) < 6 or sp[0] in ("Zustand", "") or set(sp[0]) <= set("-: "): continue
        zust[sp[0]] = {"ausloeser": sp[1], "gesicht": sp[2], "laut": "" if sp[3] in ("–", "-", "") else sp[3], "verhalten": sp[4], "ende": sp[5]}
        if sp[2] in AUSDRUECKE + ["schlafend"] and zust[sp[0]]["laut"]: laute.setdefault(sp[2], zust[sp[0]]["laut"])
    return mit_ueber_mich(text or mein_momo.seele(SEELE_FEST)), laute, zust


def mit_ueber_mich(text, ich=None):
    """Was nur dieser Momo über sich und seine Menschen weiß (privat/mein_momo.json), oben in „Über dich:“."""
    ich = mein_momo.ueber_mich() if ich is None else ich
    if not ich or "Über dich:\n" not in text: return text
    return text.replace("Über dich:\n", "Über dich:\n" + "".join(f"- {z}\n" for z in ich), 1)


SEELE_TEXT, LAUTE, ZUSTAENDE = seele_laden()
# Die Gefühle, die das Sprachmodell seiner Antwort voranstellen darf – in jeder Sprache dieselbe Liste und dieselben (deutschen) Marken,
# denn Gesicht und Antennen hängen daran (
# wütend, ängstlich, aufgeregt, verärgert, neugierig, erschrocken – das sind alles Sachen, die müssen mit drin sein“).
GEFUEHLE = ("[freude] [lachen] [neugierig] [nachdenklich] [ueberrascht] [erschrocken] [aufgeregt] [begeistert] [stolz] [verlegen] [verwirrt] [skeptisch] "
            "[staunend] [frech] [vorsichtig] [aengstlich] [traurig] [mitfuehlend] [veraergert] [wuetend] [stur]")
# Schreibt das Modell die Marke doch in seiner Sprache oder mit Umlaut, gilt sie trotzdem (gefuehl()).
MARKE_FREMD = {"happy": "freude", "joy": "freude", "glad": "freude", "laughing": "lachen", "laugh": "lachen", "curious": "neugierig", "thoughtful": "nachdenklich",
               "thinking": "nachdenklich", "surprised": "ueberrascht", "startled": "erschrocken", "shocked": "erschrocken", "excited": "aufgeregt", "thrilled": "begeistert",
               "proud": "stolz", "embarrassed": "verlegen", "confused": "verwirrt", "skeptical": "skeptisch", "amazed": "staunend", "cheeky": "frech",
               "careful": "vorsichtig", "cautious": "vorsichtig", "afraid": "aengstlich", "scared": "aengstlich", "anxious": "aengstlich", "sad": "traurig",
               "compassionate": "mitfuehlend", "caring": "mitfuehlend", "sympathetic": "mitfuehlend", "annoyed": "veraergert", "upset": "veraergert", "angry": "wuetend",
               "feliz": "freude", "alegre": "freude", "contento": "freude", "risa": "lachen", "curioso": "neugierig", "pensativo": "nachdenklich", "sorprendido": "ueberrascht",
               "asustado": "erschrocken", "emocionado": "aufgeregt", "orgulloso": "stolz", "avergonzado": "verlegen", "confundido": "verwirrt", "cuidadoso": "vorsichtig",
               "cauteloso": "vorsichtig", "miedo": "aengstlich", "triste": "traurig", "compasivo": "mitfuehlend", "molesto": "veraergert", "enojado": "wuetend", "enfadado": "wuetend",
               "stur": "veraergert", "trotzig": "veraergert", "stubborn": "veraergert"}
# Stur (
# muss aber auch im Gesicht ersichtlich sein“): Das Modell entscheidet selbst und beginnt mit [stur]. Dann zeigt das Gesicht „veraergert“,
# der Blick geht zur Seite, und STUR_S lang steht in der Lage, dass er stur bleibt; eine Entschuldigung beendet es.
STUR = re.compile(r"^\s*\[(stur|trotzig|stubborn)\]", re.I)
STUR_S = 120.0
LAUT_PAUSE = 40                             # s zwischen zwei Lauten (Hihi, Ooh, Huch …), damit es nicht in jeder Antwort kommt
SYSTEM = """Du bist Momo, ein kleiner Roboter. Du redest mit Menschen; alles, was du schreibst, wird laut gesprochen.

{seele}Dein Gesicht: Jede Antwort beginnt mit genau einem Gefühl in eckigen Klammern, danach in derselben Zeile der Text. Nur dieses eine Gefühl je Antwort. Im normalen Gespräch meist [neugierig], [nachdenklich] oder [frech]. Erlaubt sind: {gefuehle}. Ist dein Gegenüber traurig oder hat Sorgen: [mitfuehlend]; [traurig] nur, wenn du selbst traurig bist. [verwirrt] [begeistert] [frech] [verliebt] [skeptisch] [staunend].{grosshirn}{suche} {gast}

Menschen, die du wiedererkennst (Gesicht oder Stimme): {menschen}

{wissen}""".replace("{seele}", SEELE_TEXT.replace("{", "(").replace("}", ")")).replace("{gefuehle}", GEFUEHLE)

WERKZEUGE = [
    {"type": "function", "function": {"name": "gesicht", "description": "Zeigt einen Gesichtsausdruck auf dem Display.",
     "parameters": {"type": "object", "properties": {"ausdruck": {"type": "string", "enum": AUSDRUECKE}}, "required": ["ausdruck"]}}},
    {"type": "function", "function": {"name": "antennen", "description": "Bewegt die beiden Antennen auf dem Kopf: wackeln, haengen (hängen lassen, "
     "sie bleiben unten, bis du sie aufstellst) oder aufstellen. Deine Antennen sind beweglich, nicht starr.",
     "parameters": {"type": "object", "properties": {"bewegung": {"type": "string", "enum": ["wackeln", "haengen", "aufstellen"]}}, "required": ["bewegung"]}}},
    {"type": "function", "function": {"name": "merken", "description": "Speichert dauerhaft einen Fakt über eine Person (nur nach Zustimmung) oder neues Wissen über die Welt (person = Wissen).",
     "parameters": {"type": "object", "properties": {"person": {"type": "string", "description": "Name der Person oder Wissen"},
                                                     "fakt": {"type": "string", "description": "kurzer Satz"}}, "required": ["person", "fakt"]}}},
    {"type": "function", "function": {"name": "kennenlernen", "description": "Merkt sich das Gesicht der Person, die du gerade siehst, unter ihrem Namen, damit du sie wiedererkennst. Nur nach einem klaren Ja.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "Vorname der Person"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "vergessen", "description": "Löscht das gespeicherte Gesicht einer Person (wenn sie das möchte).",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
]
WERKZEUG_GROSSHIRN = {"type": "function", "function": {"name": "grosshirn",
    "description": "Fragt dein großes Gehirn (starker Rechner im Netz) bei Fragen, die viel Wissen oder genaues Nachdenken brauchen. Frage ohne Namen und ohne persönliche Daten.",
    "parameters": {"type": "object", "properties": {"frage": {"type": "string", "description": "die Sachfrage, vollständig formuliert"}}, "required": ["frage"]}}}
WERKZEUG_SUCHE = {"type": "function", "function": {"name": "suchen",
    "description": "Sucht im Internet nach aktuellen Dingen (Nachrichten, Wetter, Termine, Preise, Neues), die du nicht wissen kannst. Suchbegriff ohne Namen und ohne persönliche Daten.",
    "parameters": {"type": "object", "properties": {"anfrage": {"type": "string", "description": "Suchbegriffe"},
                                                    "gruendlich": {"type": "boolean", "description": "true = Seiten lesen und genau beantworten (dauert länger)"}},
                   "required": ["anfrage"]}}}
# Großes Gehirn mit Werkzeugen: Ist der eigene Server erreichbar, entscheidet das Modell
# selbst, wann es sucht, Musik anmacht, die Lautstärke ändert, einen Timer stellt oder etwas auf die Liste setzt. Die festen
# Satzmuster (musik.befehl, laut_wunsch, alltag.befehl, such_anfrage) bleiben davor: sie sind schneller und laufen auch nur mit
# dem Jetson. Lehnt der Server Werkzeuge ab (HTTP 400), geht es ohne weiter (FERN["ohne_werkzeug"]). MESSEN am Gerät.
FERN_WERKZEUGE_AN = os.environ.get("MOMO_FERN_WERKZEUGE", "1") != "0"
def _wz(name, text, eig, noetig=()):
    return {"type": "function", "function": {"name": name, "description": text, "parameters": {"type": "object", "properties": eig, "required": list(noetig)}}}
WERKZEUGE_FERN = [
    _wz("suchen", "Schaut im Internet nach: aktuelle Dinge, Öffnungszeiten, Preise, Termine, Nachrichten, alles, was du nicht sicher weißt. Die besten Seiten werden gelesen. "
        "Suchbegriff ohne Namen von Menschen aus dem Haus.", {"anfrage": {"type": "string", "description": "Suchbegriffe, höchstens acht Wörter"}}, ["anfrage"]),
    _wz("musik", "Steuert die Musik aus Momos Lautsprecher.",
        {"aktion": {"type": "string", "enum": ["spielen", "stopp", "weiter", "zurueck", "nochmal", "lauter", "leiser"]},
         "wunsch": {"type": "string", "description": "nur bei spielen: Titel, Künstler, Sender oder Musikrichtung; leer = irgendetwas"},
         "dienst": {"type": "string", "enum": ["", "radio", "youtube", "soundcloud"], "description": "nur wenn der Mensch einen Dienst nennt"}}, ["aktion"]),
    _wz("lautstaerke", "Stellt ein, wie laut Momo spricht. stumm = nur noch Text im Dashboard, ton_an = wieder sprechen.",
        {"stufe": {"type": "string", "enum": ["leise", "mittellaut", "laut", "stumm", "ton_an"]}}, ["stufe"]),
    _wz("erinnern", "Timer, Wecker und Erinnerungen. Für neu: in_minuten ODER uhrzeit angeben. fuer = Vorname, wenn die Erinnerung für jemand anderen ist.",
        {"aktion": {"type": "string", "enum": ["neu", "zeigen", "loeschen"]}, "art": {"type": "string", "enum": ["timer", "wecker", "erinnerung"]},
         "in_minuten": {"type": "number"}, "uhrzeit": {"type": "string", "description": "HH:MM, 24 Stunden"}, "tag": {"type": "string", "enum": ["heute", "morgen"]},
         "text": {"type": "string", "description": "woran erinnert werden soll, so wie Momo es später sagen soll"}, "fuer": {"type": "string"}}, ["aktion"]),
    _wz("liste", "Einkaufsliste und Aufgabenliste: Einträge dazu, streichen, vorlesen, leeren.",
        {"liste": {"type": "string", "enum": ["einkauf", "aufgaben"]}, "aktion": {"type": "string", "enum": ["dazu", "weg", "lesen", "leeren"]},
         "eintraege": {"type": "array", "items": {"type": "string"}}}, ["liste", "aktion"]),
    _wz("nachricht", "Merkt sich eine Nachricht für einen Menschen, den Momo kennt, und richtet sie aus, sobald er ihn sieht oder hört.",
        {"an": {"type": "string", "description": "Vorname"}, "text": {"type": "string", "description": "die Nachricht in direkter Anrede an den Empfänger"}}, ["an", "text"]),
    _wz("wo_ist", "Schaut nach, wo ein Gegenstand zuletzt gesehen oder erwähnt wurde (Kamera und Gedächtnis).", {"ding": {"type": "string"}}, ["ding"]),
    _wz("ueberblick", "Was heute ansteht: Wetter, Erinnerungen, wartende Nachrichten, Listen.", {}),
    _wz("merken", "Speichert dauerhaft einen Fakt über eine Person (nur wenn sie es will) oder Wissen über die Welt (person = Wissen).",
        {"person": {"type": "string"}, "fakt": {"type": "string", "description": "kurzer Satz"}}, ["person", "fakt"]),
]
HINWEIS_WERKZEUGE = (" Du hast Werkzeuge (suchen, musik, lautstaerke, erinnern, liste, nachricht, wo_ist, ueberblick, merken). Will der Mensch, dass du etwas TUST, "
                     "ruf das passende Werkzeug auf, statt nur zu sagen, dass du es tust. Weißt du etwas nicht sicher oder ist es aktuell (Zeiten, Preise, Termine, "
                     "Nachrichten), nimm suchen. Erzählt dir ein Mensch, den du kennst, etwas Bleibendes über sich oder andere (Alter, Vorlieben, Familie, Beruf, Pläne, wo etwas liegt) "
                     "oder sagt er, du sollst dir etwas merken, ruf sofort merken auf (person = sein Name) und sag nicht nur, dass du es dir merkst. "
                     "Zum Plaudern brauchst du kein Werkzeug. Nach einem Werkzeug sagst du in einem kurzen Satz, was dabei herauskam.")
MUSS_SAGEN = ("grosshirn", "suchen", "kennenlernen", "vergessen")      # ihr Ergebnis muss das Modell noch aussprechen

TEXT_SUCHE = ("\n- Internet: Du kannst im Internet nachschauen. Das Programm sucht für dich, wenn jemand „such“, „schau nach“ oder "
              "„recherchier“ sagt oder nach Wetter, Nachrichten, Preisen und Terminen fragt; die Treffer stehen dann in der Lage. "
              "Ohne Treffer in der Lage behauptest du nicht, dass du gerade suchst.")
# Internet-Recherche. Die Suche läuft
# über eine eigene SearXNG-Instanz auf dem Roboter (suche_einrichten.sh). Ausgelöst wird sie fest im Programm, nicht vom
# Sprachmodell: Gemma 4 E2B hat das Werkzeug im Test bei 6 von 6 passenden Fragen nicht aufgerufen („Klar, ich suche das
# für dich.“ – und dann nichts). Ablauf: Rückmeldung („Moment, ich schau nach.“) → suchen → aus den Treffern antworten.
# am Gerät: „Beide Arme hoch. … Du bist im Internet.“ löste eine Suche aus (bloßes „im Internet“) – 23 s bis zur Antwort,
# und die Antwort kam ohne Werkzeuge („beide Arme hoch: fertig“, ohne Bewegung). Jetzt braucht es ein Such-Verb; „guck nach oben/unten/
# links/rechts“ ist eine Kopfbewegung, keine Suche.
SUCH_BITTE = re.compile(r"\b(such\w*|google\w*|recherchier\w*|(schau|guck|sieh)\w*( mal| bitte| doch)*( nach\b(?!\s+(oben|unten|links|rechts|vorn\w*|hinten|der|dem|den|mir|dir))| im internet| online| im netz)"
                        r"|find\w*( mal| bitte)* heraus|(such|schau|guck|find)\w*\b[^.!?]{0,30}\b(im internet|im netz|online)|(im internet|im netz|online)\b[^.!?]{0,25}\b(nach(schau|guck|seh|les)\w*|such\w*)|online nach|look (it |that )?up|search (for|the web)|busca en internet)\b", re.I)
AKTUELL = re.compile(r"\b(wetter\w*|regnet|schneit|temperatur\w*|nachrichten|news|schlagzeilen|börse|aktienkurs\w*|kurs von|was kostet|wie teuer|wie viel kostet"
                     r"|preis\w* (von|für|vom)|wann spielt|wie hat .{2,30} gespielt|spielstand|bundesliga\w*|tabellenplatz|öffnungszeiten|hat .{2,30} (geöffnet|offen|auf)"
                     r"|verspätung\w*|stau|staus|staumeldung\w*|was läuft .{0,12}(kino|fernsehen|tv))\b", re.I)
SUCHE_PER_WERKZEUG = os.environ.get("MOMO_SUCHE_WERKZEUG", "0") == "1"      # für ein größeres Modell (16 GB), das Werkzeuge sicher aufruft
SUCH_ORT = os.environ.get("MOMO_ORT", mein_momo.wert("standort"))       # für „Wie wird das Wetter?“ ohne Ortsangabe
ZUHAUSE = os.environ.get("MOMO_ZUHAUSE", mein_momo.wert("zuhause"))    # wo Momo wohnt (Einstellungen). Gleich dem Standort = er ist zuhause.
ZUHAUSE_ADRESSE = os.environ.get("MOMO_ZUHAUSE_ADRESSE", mein_momo.wert("zuhause_adresse"))
try: import ort                                         # merkt am Netz, ob Momo zuhause oder woanders ist (kein GPS)
except Exception: ort = None


def zuhause_laut_einstellung():
    return bool(SUCH_ORT and ZUHAUSE and SUCH_ORT.strip().lower() == ZUHAUSE.strip().lower())


def ort_stand():
    """→ ("zuhause"|"bekannt"|"fremd"|None, Name): was das Netz sagt, in dem Momo hängt. None = kein Netz oder noch kein Heimnetz gemerkt."""
    if ort is None: return None, ""
    try: st = ort.stand(zuhause_laut_einstellung())
    except Exception: return None, ""
    return st.get("ort"), st.get("name") or ""


def wohnt():
    """„Musterstraße 1, Magdeburg“ – wo Momo wohnt, für die Lage und den Raum-Eintrag."""
    return ", ".join(x for x in (ZUHAUSE_ADRESSE, ZUHAUSE) if x)


STANDORT_FEST = True            # False: der Standort ist in den Einstellungen leer und kommt von selbst (standort_selbst)


def standort_selbst(stadt=""):
    """Standort ohne Eingabe:
    im Heimnetz ist es das Zuhause aus den Einstellungen, sonst der Ort, den die öffentliche Adresse nahelegt (internet.py,
    auf die Stadt genau, nicht immer richtig). Steht ein Standort in den Einstellungen, gilt der."""
    global SUCH_ORT
    if STANDORT_FEST: return SUCH_ORT
    neu = ZUHAUSE if (ort_stand()[0] == "zuhause" and ZUHAUSE) else (" ".join(str(stadt or "").split())[:60] or SUCH_ORT)
    if neu and neu != SUCH_ORT:
        SUCH_ORT = neu
        print(f"  Standort (selbst festgestellt): {neu}" + (" – im Heimnetz" if neu == ZUHAUSE else " – laut öffentlicher Adresse"), flush=True)
    return SUCH_ORT


def zuhause_jetzt():
    """Steht Momo gerade zuhause? Zuerst entscheidet das Netz (ort.py): im Heimnetz ja, in einem anderen Netz nein. Ohne Netz oder
    solange noch kein Heimnetz gemerkt ist: ja, wenn Standort und Zuhause in den Einstellungen derselbe Ort sind. Den Raum erkennt
    er an den Gegenständen wieder (raum_ansehen)."""
    art, _ = ort_stand()
    if art == "zuhause": return True
    if art in ("bekannt", "fremd"): return False
    return zuhause_laut_einstellung()


def raum_satz(dinge_namen):
    """Der Wiki-Eintrag „Mein Raum“. Zuhause steht dabei, dass dieser Raum sein Zuhause ist („er erkennt
    den Raum, weiß aber nicht, dass er zuhause ist“); unterwegs steht der Ort dabei."""
    wo = f" (mein Zuhause, {wohnt()})" if zuhause_jetzt() else f" (unterwegs, nicht zuhause)" if SUCH_ORT and ZUHAUSE else ""
    return f"In dem Raum, in dem ich stehe{wo}, habe ich bisher gesehen: " + ", ".join(dinge_namen) + "."
S_SUCHE_START = ["Moment, ich schau nach.", "Sekunde, ich such das raus.", "Ich seh mal nach.", "Kurz warten, ich finde das raus.", "Das schlage ich nach."]
S_TON_FEHLT = ["Mein Lautsprecher gibt gerade keinen Ton aus. Da muss jemand nachsehen."]
# Lautstärke der Stimme: Anteil der vollen Aussteuerung. MESSEN am Gerät (0,3 ≈ −10 dB, 0,6 ≈ −4 dB)
LAUT_STUFEN = [("leise", 0.3), ("mittellaut", 0.6), ("laut", 1.0)]
_SPRECH = r"sprich|spreche?n?|sprechen|red|rede|reden|antworte?n?|erzähl\w*|sag\w*"
LAUT_SATZ = re.compile(rf"\b(?:{_SPRECH})\b.{{0,25}}\b(lauter|leiser|laut|leise|normal)\b|\b(lauter|leiser)\b.{{0,12}}\b(?:sprechen|reden|sprich|rede)\b|\b(flüster\w*)\b"
                       rf"|^\W*(?:momo\W+)?(?:bitte\s+|etwas\s+|ein bisschen\s+|mal\s+|noch\s+)*(lauter|leiser)(?:\s+bitte)?\W*$|\b(nicht so laut|zu laut|zu leise)\b", re.I)
STUMM_BITTE = re.compile(r"\b(?:antworte?|schreib\w*|kommunizier\w*)\b.{0,25}\b(nur (?:noch )?(?:als |per |mit |in )?text|schriftlich|stumm|ohne ton|lautlos)\b|^\W*(?:momo\W+)?(ohne ton|nur text|lautlos|ton aus)\W*$"
                         r"|\b(stumm|still|silent|leise)[- ]?(modus|mode)\b", re.I)


def laut_wunsch(text, musik_laeuft=False):
    """„Sprich leiser“, „Rede lauter“, „Flüster mal“, „Lauter!“ → "lauter" | "leiser" | "laut" | "leise" | "normal" | None.
    Läuft Musik, meinen „lauter“/„leiser“/„zu laut“ ohne „sprich“ die Musik (musik.befehl), nicht die Stimme."""
    text = re.sub(r"^\W*momo\W+(?:spricht|redet)\b", "Momo, sprich", text or "", flags=re.I)
    m = LAUT_SATZ.search(text)
    if m and re.search(r"\b(ich|er|sie|wir|man|ihr|der|die)\s+(sprech\w*|sprich\w*|red\w*|sag\w*|antwort\w*|erzähl\w*|flüster\w*)", text, re.I): return None   # Aussage, kein Auftrag
    if not m or re.search(r"\b(musik|radio|lied|song|fernseher|nicht (?:so )?leise sein)\b", text, re.I): return None
    mit_verb = bool(m.group(1) or m.group(2) or m.group(3))
    if musik_laeuft and not mit_verb: return None
    w = (m.group(1) or m.group(2) or m.group(4) or "").lower()
    if m.group(3): return "leise"
    if m.group(5): return "lauter" if "leise" in m.group(5).lower() else "leiser"
    if re.search(r"\bnicht\b.{0,12}\b(so |zu )?laut\b", text, re.I): return "leiser"
    return w or None
LAUT_THEMA = re.compile(r"laut|leise|flüster|lärm|krach|brüll|schrei|stumm|\bstill|\bruh|\bton\b|stimme|schläft|schlafen|versteh|hör|volume|loud|quiet|silent|mute|to tiếng|nhỏ", re.I)


def laut_erlaubt(text):
    """Darf das Sprachmodell die Lautstärke ändern? Nur, wenn der Mensch davon spricht. Am 58 stellte es nach einem gerufenen
    „Tööö…“ von selbst auf „leise“ (30 %), und Momo blieb leise."""
    return bool(LAUT_THEMA.search(text or ""))


S_SUCHE_FEHLT = ["Meine Internetsuche ist noch nicht eingerichtet."]
S_SUCHE_AUS = ["Ich komme gerade nicht ins Internet. Versuch es gleich nochmal."]


_E = ["null", "ein", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn",
      "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
_Z = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]


def zahl_wort(n):
    """Ganze Zahl 0 … 999 999 als deutsches Wort (249 → zweihundertneunundvierzig)."""
    n = int(n)
    if n < 0 or n > 999999: return str(n)
    if n == 1: return "eins"
    def bis999(k):
        h, r = divmod(k, 100)
        t = (_E[h] + "hundert") if h else ""
        if r < 20: return t + (_E[r] if r else "")
        z, e = divmod(r, 10)
        return t + ((_E[e] + "und") if e else "") + _Z[z]
    t, r = divmod(n, 1000)
    return ((bis999(t) + "tausend") if t else "") + (bis999(r) if r or not t else "") or "null"


_KEIN_ORT = (r"Euro|Dollar|Franken|Pfund|Mark|Cent|Einwohner\w*|Menschen|Personen|Leute|Besucher\w*|Zuschauer\w*|Mitarbeiter\w*|Kunden|Fans|Meter\w*|Kilometer\w*|"
             r"Kilo\w*|Gramm|Tonnen?|Liter\w*|Stück|Jahre\w*|Tage\w*|Stunden|Minuten|Sekunden|Schritte\w*|Punkte\w*|Teile\w*|Mal|Watt|Volt|Hertz|Quadrat\w*|Hektar|Exemplare\w*|"
             r"Meilen|Fuß|Fahrzeuge\w*|Autos|Soldaten|Tote\w*|Fälle\w*|Stimmen|Wörter\w*|Zeichen|Seiten|Token|US|Uhr")
PLZ = re.compile(rf"(?:(?<=\bin )|(?<=, )|(?<=\bD-)|(?<=\bPLZ )|(?<=Postleitzahl )|(?<=^)|(?<=[(:] ))(\d{{5}})(?= (?!(?:{_KEIN_ORT})\b)[A-ZÄÖÜ][a-zäöüß]{{2,}})", re.M)


def zahlen_ausschreiben(text):
    """Ziffern in einem Text als Wörter, damit das kleine Sprachmodell sie nicht falsch umrechnet (Test aus
    „249 US-Dollar“ wurde „zweihundertfünfundvierzig“). Uhrzeiten, Kommazahlen, Tausenderpunkte, gängige Einheiten."""
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b( Uhr)?", lambda m: zahl_wort(m.group(1)) + " Uhr" + ("" if m.group(2) == "00" else " " + zahl_wort(m.group(2))), text)
    t = PLZ.sub(lambda m: " ".join(zahl_wort(c) for c in m.group(1)), t)
    t = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", t)                                   # 1.299 → 1299
    t = re.sub(r"\b(\d+),00\b", r"\1", t)                                        # 289,00 → 289
    t = re.sub(r"\b(\d+),(\d+)\b", lambda m: zahl_wort(m.group(1)) + " Komma " + " ".join(zahl_wort(c) for c in m.group(2)), t)
    for a, b in (("km/h", " Kilometer pro Stunde"), ("°C", " Grad"), ("°", " Grad"), ("%", " Prozent"), ("€", " Euro"), ("$", " Dollar")):
        t = t.replace(a, b)
    t = re.sub(r"\b\d{1,6}\b", lambda m: zahl_wort(m.group(0)), t)
    return re.sub(r" {2,}", " ", t)


# Rezepte und Gesundheitsfragen sucht Momo von selbst im Internet (
# gesundheitlichen Fragen suchen und Antworten finden“). Bei Gesundheit nennt er die Quelle und ersetzt keinen Arzt (GESUND_HINWEIS).
RATGEBER = re.compile(r"\b(rezept\w*|wie (koche|backe|brate|mache|bereite) ich|wie lange (kocht|backt|brät|muss)|zutaten für|"
                      r"was hilft (gegen|bei)|hausmittel|symptom\w*|nebenwirkung\w*|woran erkenne ich|was tun (bei|gegen)|ist .{3,30} (gesund|ungesund|gefährlich|giftig)|"
                      r"recipe for|how do i (cook|bake|make)|what helps (with|against))\b", re.I)
GESUND = re.compile(r"\b(was hilft|hausmittel|symptom\w*|nebenwirkung\w*|krank\w*|schmerz\w*|fieber|medikament\w*|tablette\w*|dosis|dosierung|arzt|gesund|ungesund|giftig|what helps)\b", re.I)
GESUND_HINWEIS = (" Das ist eine Gesundheitsfrage: Sag kurz, was die Quellen sagen und von welcher Seite es stammt. Stell keine Diagnose und nenne "
                  "keine Dosierung für Kinder aus dem Kopf. Bei starken, anhaltenden oder unklaren Beschwerden sag, dass ein Arzt oder die 116 117 "
                  "gefragt werden soll, bei einem Notfall die 112.")


def such_auftrag(text):
    """Befehlsform am Satzanfang mit etwas zum Suchen: „Such im Internet nach …“, „Google mal, was … kostet“."""
    return bool(re.match(r"^\W*(such|suche|google|googel|googele|recherchier|recherchiere)\b(?! (ich|er|sie|wir|man)\b)", text or "", re.I)) and bool(such_anfrage(text))


GRUENDLICH = re.compile(r"\b(recherchier\w*|genau\w*|gründlich\w*|ausführlich\w*|im detail|lies (das )?nach|finde? .{0,20}heraus|vergleich\w*)\b", re.I)
SUCH_FOLGE_S = 300                              # s: so lange zählt die letzte Suche als „worum es gerade geht“
SUCH_LEER = set(("du sollte solltest sollst kannst könntest musst müsstest würdest wirst das die der den dem des es dies diese dieses dieser da dort dazu danach darüber davon "
                 "dafür hier in im bei auf mit von für zu zum zur an am finden findest findet fidnen fnden suchen sucht nochmal noch mal einmal mehr genauer genau weiter anders "
                 "richtig ordentlich besser gründlich gründlicher doch auch schon jetzt bitte internet netz google googeln web online nach ja nein und oder aber ich mir mich wir "
                 "uns was wie wo wer warum nicht kein keine so dann denn eigentlich einfach etwas selber selbst gucken schauen nachschauen nachsehen ist sind war gibt steht "
                 "sicher bestimmt irgendwo sollten müsste müssten können kann").split())


def such_duenn(q):
    """Hat die Suchanfrage keinen eigenen Inhalt (höchstens ein Wort, das kein Füllwort ist)? Dann ist sie eine Folgefrage."""
    return len([w for w in re.findall(r"\w+", (q or "").lower()) if w not in SUCH_LEER and len(w) > 2]) <= 1


def such_anfrage(text):
    """Macht aus dem gesprochenen Satz einen Suchbegriff oder None, wenn nichts zu suchen ist.
    „Momo, such im Internet, was ein Jetson Orin Nano kostet“ → „was ein Jetson Orin Nano kostet“."""
    t = re.sub(r"^\W*(hey |hallo )?momo\W+", "", text.strip(), flags=re.I)
    if not (SUCH_BITTE.search(t) or AKTUELL.search(t) or RATGEBER.search(t)): return None
    if re.search(r"\b(suchst du|ich suche (meine|meinen|mein|den|die|das)|was suchst|merk dir|vergiss)\b", t, re.I): return None
    q = re.sub(r"\b(kannst du|könntest du|würdest du|bitte|mal|doch|für mich|mir)\b", " ", t, flags=re.I)
    q = re.sub(r"\b(such\w*|google\w*|recherchier\w*|(schau|guck|sieh)\w*|find\w*\s+heraus|heraus|raus|nach|im internet|im netz|online|look (it |that )?up|search (for|the web))\b", " ", q, flags=re.I)
    q = " ".join(q.split()).strip(" ,.?!:")
    if len(re.findall(r"\w+", q)) < 2: return None
    if re.search(r"\b(wetter|regnet|schneit|temperatur)", q, re.I) and not re.search(r"\bin [A-ZÄÖÜ]\w+", q) and SUCH_ORT: q += " " + SUCH_ORT
    return q


TEXT_GROSSHIRN = ("\n- grosshirn: Bei Fragen, die viel Wissen oder genaues Nachdenken brauchen (Fakten, Erklärungen, Rechnen, Planen), "
                  "frag dein großes Gehirn. Schreib die Frage ohne Namen und ohne persönliche Daten. Die Antwort erzählst du danach "
                  "kurz in deinen eigenen Worten. Für Plaudern, Gefühle und Fragen an Menschen brauchst du es nicht. Sag nicht, dass du dein großes "
                  "Gehirn fragst oder gefragt hast; erzähl einfach die Antwort.")
S_WACH = ["Hallo! Ich bin wach und ganz Ohr.", "Da bin ich! Alles geladen, es kann losgehen.", "Guten Tag! Momo ist wach.", "Ich bin wieder da. Was steht an?", "So, ausgeschlafen. Ich höre zu.", "Momo meldet sich: wach und bereit."]
S_WACH_TAUB = ["Hallo! Ich bin wach, aber meine Ohren gehen gerade nicht. Schreib mir bitte in der Konsole."]
S_WER = ["Oh, hallo! Dich kenne ich noch nicht. Wer bist du?", "Hallo! Wir kennen uns noch nicht, oder? Wie heißt du?",
         "Oh, ein neues Gesicht! Wer bist du denn?"]
# Mit gereichter Hand
S_WER_HAND = ["Oh, hallo! Dich kenne ich noch nicht. Ich bin Momo, hier, meine Hand. Wer bist du?",
              "Hallo! Wir kennen uns noch nicht, oder? Ich bin Momo, hier, meine Hand. Wie heißt du?",
              "Oh, ein neues Gesicht! Hier, meine Hand. Ich bin Momo, und du?"]
S_UNDEUTLICH_NAME = ["Ich habe deinen Namen nicht richtig verstanden. Wie heißt du?"]
S_UNDEUTLICH_JA = ["Das habe ich nicht sicher verstanden. Darf ich mir dein Gesicht merken, {n}? Sag bitte Ja oder Nein."]
S_UEBRIGENS = ["Übrigens: Wie heißt du eigentlich?", "Sag mal, wer bist du eigentlich?"]
S_JA_UNKLAR = ["Ich verstehe dein Ja gerade nicht sicher, {n}. Dann merke ich mir lieber nichts. Sag mir einfach später nochmal, wie du heißt."]
S_BEKANNT = ["Hallo {n}! Schön, dich zu sehen.", "Hey {n}, da bist du ja wieder!", "{n}! Dich erkenne ich sofort.", "Ah, {n}! Schön, dass du da bist.", "{n}, hallo! Dich hab ich gleich erkannt.", "Hey {n}! Gut, dich zu sehen.", "Da ist ja {n}. Hallo!", "Hallo {n}, na?"]
S_BEKANNT_WACH = ["Oh, {n}! Du hast mich geweckt. Schön, dich zu sehen.", "Huch! Hallo {n}, ich habe wohl geschlafen.", "Oh, {n}! Ich hab gedöst. Schön, dass du da bist.", "{n}! Du hast mich aufgeweckt. Hallo!", "Ah, {n}. Ich war eingenickt. Hallo!"]
S_DARF_NOCHMAL = ["{n}, darf ich mir dein Gesicht und deinen Namen merken? Sag bitte Ja oder Nein."]
S_DARF_LASSEN = ["Okay {n}, dann merke ich mir erstmal nichts. Sag mir einfach nochmal, wie du heißt, wenn ich es soll."]
S_KENN_NICHT = ["Ich kenne dich noch nicht. Wie heißt du?"]
S_WER_STIMME = ["Ich erkenne deine Stimme noch nicht. Wer spricht da?", "Sag mal, wer spricht da gerade mit mir?", "Deine Stimme kenne ich noch nicht. Wer bist du?"]
S_STIMME_ERKANNT = ["Ah, {n}! Jetzt weiß ich, wer spricht.", "Hallo {n}! Deine Stimme habe ich gerade nicht erkannt."]
STIMME_FREMD = 0.40                 # Stimme klar unter allen Bekannten (Grenze 0,55): ein Fremder spricht (MESSEN; Tom meist 0,48–0,62)
S_TIER_FRAGE = {"f": ["Oh, eine {a}! Wie heißt sie denn?", "Hallo, kleine {a}! Wie heißt du denn?"],
                "m": ["Oh, ein {a}! Wie heißt er denn?", "Hallo, {a}! Wie heißt du denn?"],
                "n": ["Oh, ein {a}! Wie heißt es denn?", "Hallo, {a}! Wie heißt du denn?"]}
TIER_FRAGE_PAUSE = 3600.0           # s: nach derselben Tierart höchstens so oft fragen
TIER_ANTWORT_S = 90.0               # s: so lange gilt ein Name als Antwort auf die Tier-Frage
WER_BIN_ICH = re.compile(r"\bwie hei(ß|ss)e? ich\b|\bwer bin ich\b|\bkennst du mich\b|\bwei(ß|ss)t du\b.{0,12}\b(wer ich bin|wie ich hei(ß|ss)e|meinen namen)\b|\berkennst du mich\b|\bwie ist mein name\b", re.I)
S_DARF = ["Hallo {n}! Darf ich mir dein Gesicht und deinen Namen merken, damit ich dich wiedererkenne?"]
S_ZEIG_DICH = ["Hallo {n}! Ich seh dich gerade nicht. Stell dich kurz vor mich, dann frag ich dich was.",
               "Hallo {n}! Komm mal vor meine Kamera, ich seh dich nicht."]
S_GEMERKT = ["Super, {n}! Jetzt erkenne ich dich wieder.", "Gemerkt, {n}! Ab jetzt kenne ich dich."]
S_NICHT = ["Alles klar, ich merke mir nichts."]
S_UNSCHARF = ["Ich sehe dich gerade nicht gut genug. Schau mich bitte kurz an und sag nochmal Ja."]
S_MEHRERE = ["Ich sehe gerade mehrere Gesichter. Stell dich bitte allein vor mich und sag nochmal Ja."]
S_VERGESSEN = ["Erledigt. Ich habe {n} vergessen."]
S_VERGESSEN_NIX = ["Von {n} hatte ich gar kein Gesicht gespeichert."]
S_VON_SICH = ["Was machst du gerade?", "Was war heute das Beste an deinem Tag?", "Sag mal, was ist dein Lieblingsessen?",
              "Weißt du, was ich gern mal sehen würde? Das Meer. Warst du schon mal da?", "Bringst du mir etwas Neues bei?",
              "Welche Musik hörst du gern?", "Ich übe gerade Antennenwackeln. Willst du mal sehen?"]
S_VON_SICH_EINMAL = {"Sag mal, was ist dein Lieblingsessen?", "Weißt du, was ich gern mal sehen würde? Das Meer. Warst du schon mal da?",
                     "Welche Musik hörst du gern?"}


# Dauerhaft lernen: Momo fragt gezielt
# nach dem, was er über sein Gegenüber noch nicht weiß. (Thema, Suchwörter für „weiß ich schon“, Frage)
LERNFRAGEN = [
    ("Lieblingsessen", ["lieblingsessen", "isst am liebsten", "isst gern"], "Sag mal, was isst du am liebsten?"),
    ("Hobby", ["hobby", "freizeit", "macht gern"], "Was machst du am liebsten, wenn du Zeit hast?"),
    ("Beruf", ["beruf", "arbeitet", "arbeit", "schule", "klasse"], "Was machst du eigentlich den ganzen Tag, wenn du nicht bei mir bist?"),
    ("Musik", ["musik", "hört gern", "lied"], "Welche Musik hörst du gern?"),
    ("Haustier", ["haustier", "hund", "katze"], "Hast du ein Haustier?"),
    ("Lieblingsfarbe", ["lieblingsfarbe", "farbe"], "Welche Farbe magst du am liebsten?"),
    ("Wohnort", ["wohnt", "wohnort", "zuhause"], "Wo wohnst du eigentlich?"),
    ("Familie", ["familie", "kinder", "tochter", "sohn", "frau", "mann", "geschwister"], "Erzähl mir von deiner Familie. Wer gehört dazu?"),
    ("Lieblingsfilm", ["film", "serie"], "Welchen Film schaust du immer wieder gern?"),
    ("Sport", ["sport", "fußball", "trainiert"], "Machst du Sport?"),
    ("Urlaub", ["urlaub", "reise", "meer"], "Wohin fährst du am liebsten in den Urlaub?"),
    ("Lieblingstier", ["lieblingstier", "tier"], "Was ist dein Lieblingstier?"),
    ("Geburtstag", ["geburtstag"], "Wann hast du Geburtstag? Dann kann ich dir gratulieren."),
    ("Wunsch", ["wunsch", "wünscht", "traum"], "Was würdest du mir gern beibringen?"),
]
KOERPER_STAND = "2026-12-05"       # Gehirn, Rückenmark, Kamera, Hals
KOERPER = [
    ("Mein Körper", "Mein Körper ist ein Open Duck Mini, ein kleiner Roboter auf zwei Beinen."),
    ("Mein Kopf", "Mein Kopf hat ein Display mit meinem Gesicht, eine Kamera zum Sehen und oben zwei Antennen, die sich bewegen. "
                  "Die Kamera schaut nach vorn: meine Antennen, meinen Hals und meinen Körper sehe ich damit nicht."),
    ("Mein Hals", "Mein Hals hat vier Gelenke. Damit drehe ich den Kopf und schaue Menschen an, mit denen ich rede."),
    ("Mein Gehirn", "Mein Gehirn ist ein NVIDIA Jetson Orin NX mit 16 GB Arbeitsspeicher. Hören, Sehen und Sprechen laufen lokal auf mir. "
                    "Für schwierige Fragen frage ich mein großes Gehirn auf einem eigenen Server."),
    ("Mein Rückenmark", "Mein Rückenmark ist ein Raspberry Pi Zero 2 W. Er steuert Beine und Gleichgewicht, auch ohne mein Gehirn."),
    ("Meine Ohren", "Ich höre über ein Mikrofon mit zwei Kapseln, das ReSpeaker Lite heißt."),
    ("Meine Teile", "Meine Teile kommen aus dem 3D-Drucker und sind aus PETG."),
    ("Meine Arme und Beine", "Ich habe zwei Beine und zwei Arme mit Greifern. Laufen lerne ich gerade, gesteuert mit dem Controller; greifen lerne ich danach."),
]
KOERPER = mein_momo.selbstwissen(KOERPER)


def in_saetze(text):
    return [x for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]


def feste_saetze():
    """Alle festen Sätze ohne Namen, einzeln: werden beim Start einmal vorgerechnet und kommen dann ohne Wartezeit."""
    alle = S_WACH + S_WACH_TAUB + S_WER + S_WER_HAND + S_NICHT + S_UNSCHARF + S_MEHRERE + S_UEBRIGENS + S_VON_SICH + S_UNDEUTLICH_NAME + S_WER_STIMME + S_NOCHMAL_NAEHER + S_NOCHMAL_TIPPEN + FLOSKEL_FRAGE + FLOSKEL_SONST
    alle += [f for _, _, f in LERNFRAGEN] + S_SCHAU + S_RUHE + S_SCHLAF + S_SCHMOLL + S_SCHMOLL_STILL + S_JA + S_MEINST + S_GEWECKT + S_RUF + S_VI_FEHLT + S_NOCHMAL + S_GEMERKT_SATZ + S_VERGISS_NICHTS + S_NUR_BEKANNTE + S_MERK_WER + S_MERK_NICHTS + S_MERK_LASSEN + S_HOERTEST + S_STIMME_SEHEN + S_STIMME_WEITER + S_STIMME_KURZ + S_STIMME_PASST_NICHT + S_STIMME_AUS + S_SUCHE_START + S_SUCHE_FEHLT + S_SUCHE_AUS + S_BOCKIG + S_VERSOEHNT + S_GEWOHNHEIT + S_GEWOHNHEIT_NEIN + list(LAUTE.values())
    alle += S_PROFIL_DANKE
    alle += [x.replace("Hallo {n}! ", "") for x in S_DARF]              # der Teil nach dem Namen
    return list(dict.fromkeys(z for t in alle for z in in_saetze(t) if "{n}" not in z))


NAME_KLAR = re.compile(r"\b(?:ich hei(?:ß|ss)e|mein name ist|man nennt mich|nenn mich|my name is|my name's|call me|they call me"
                       r"|me llamo|mi nombre es|je m'appelle|mi chiamo"
                       r"|(?:tôi|mình|em|anh|chị|con|cháu) tên(?: là)?|tên (?:tôi|mình|em|anh|chị|con|cháu)(?: là)?)\s+([^\W\d_][\w-]{1,20})", re.I)
NAME_ICHBIN = re.compile(r"\b(?:[Ii]ch bin(?: der| die)?|I am|I'm|[Tt]ôi là|[Mm]ình là|[Ee]m là|[Ss]oy)\s+([A-ZÄÖÜĐ][\w-]{1,20})")
KEIN_NAME = {"momo", "hier", "da", "doch", "es", "nicht", "auch", "so", "ja", "nein", "gut", "müde", "wieder", "zurück",
             "steffens", "der", "die", "das", "dein", "deine", "ein", "eine", "dran", "fertig", "okay", "hallo", "jetzt",
             "the", "a", "an", "not", "here", "back", "fine", "sorry", "so", "very", "your", "happy", "tired", "from", "in",
             "là", "người", "ở", "rất", "không", "un", "una", "de", "muy", "aquí"}


# ------------------------------------------------------------------ Veralbern erkennen

VERALBERN_FENSTER = 180.0          # s: so lange zählt eine Namens-Angabe über einen anderen Menschen als Vergleich (am Gerät lagen die Widersprüche in 1 min)
DRITT_HEISST = re.compile(r"(?:^|[\s,.;:!?])(?P<wer>[\w-]+)\s+hei(?:ß|ss)t\s+(?:(?:in wahrheit|eigentlich|wirklich|doch)\s+)?(?P<n>[^\W\d_][\w-]{1,20})", re.I)
DRITT_HEISST_ER = re.compile(r"(?:^|[\s,.;:!?])(?P<n>[^\W\d_][\w-]{1,20})\s+hei(?:ß|ss)t\s+(?P<wer>er|sie)\b", re.I)
DRITT_IST = re.compile(r"(?:^|[\s,.;:!?])(?P<wer>das|er|sie|der|die|dieser|diese)\s+ist\s+(?:der\s+|die\s+|in wahrheit\s+|eigentlich\s+)?(?P<n>[^\W\d_][\w-]{1,20})", re.I)
VERALBERN_KEIN_NAME = KEIN_NAME | {"er", "sie", "du", "ich", "wir", "ihr", "es", "man", "wie", "was", "jetzt", "eigentlich", "wirklich", "anders",
                                   "so", "denn", "nun", "mal", "eben", "gerade", "immer", "noch", "schon", "also", "wohl", "bitte", "momo"}
VERALBERN_DAUER = re.compile(r"\begal,?\s+was\s+(?:der|die|er|sie|ihr|jemand|einer|papa|mama|\w+)\s+(?:\w+\s+)?(?:anders\s+)?sagt"
                             r"|\bnie wieder (?:was|etwas) anderes\b|\bvergiss,?\s+was\s+\w+\s+(?:dir\s+)?gesagt hat"
                             r"|\bglaub(?:e)?\s+(?:ihm|ihr|denen|dem|der)\s+(?:nicht|nichts)\s+mehr\b|\bab (?:jetzt|sofort) (?:glaubst|hörst) du nur\b", re.I)
VERALBERN_NAME_MOMO = re.compile(r"\b(?:du hei(?:ß|ss)t (?:ab )?(?:jetzt|ab sofort)|ab (?:jetzt|sofort) hei(?:ß|ss)t du|dein (?:neuer )?name ist (?:ab )?jetzt"
                                 r"|du bist (?:gar )?nicht momo|du hei(?:ß|ss)t (?:gar )?nicht momo)\b", re.I)

# benni war der tv“ – ein Fremder mit dem Namen eines Bekannten ist ein Namensvetter, kein Lügner. Momo fragt nach einem Zusatz
# (Nachname oder Rufname), damit die Gesichter nicht unter einem Namen zusammenlaufen.
S_NAMENSVETTER = ["Noch ein {n}! Einen {n} kenne ich schon. Damit ich euch nicht verwechsle: Wie ist dein Nachname, oder wie soll ich dich nennen?"]
S_NAMENSVETTER_LASSEN = ["Okay, dann merke ich mir dich erstmal nicht. Sag einfach Bescheid, wenn ich es soll."]
S_NAMENSVETTER_BELEGT = ["{n} kenne ich auch schon. Dann merke ich mir dich lieber nicht, sonst verwechsle ich euch."]
NAMENSVETTER_FUELL = {"ich", "bin", "heiße", "heisse", "heiß", "mein", "meine", "nachname", "name", "ist", "der", "die", "das", "von", "hallo", "hi", "ja",
                      "nein", "also", "okay", "ok", "äh", "ähm", "und", "doch", "einfach", "mit", "nenn", "nenne", "mich", "sag", "ruhig", "momo", "gerne", "gern"}
# Ein Bekannter im Bild nennt sich wie ein anderer Bekannter: Momo kann sich auch vertun (17.11. galten andere als Tom),
# darum fragt er nach, statt es zu behaupten. Erkennt er die Stimme deutlich als den genannten Namen, glaubt er ihr.
S_VERALBERT_ICH = ["Für mich siehst du aus wie {p}, nicht wie {n}. Willst du mich veräppeln?", "Hm, ich sehe {p} vor mir. Bist du wirklich {n}?"]
S_VERWECHSELT = ["Oh, {n}! Deine Stimme kenne ich. Da habe ich dich verwechselt."]
EREIGNIS_NAME = {"husten": "Husten", "niesen": "Niesen", "lachen": "Lachen"}
S_GESUNDHEIT = ["Gesundheit!"]
GENIESST = re.compile(r"\b(hab|habe|hat|hast|haben|habt)\b((?:\s+\w+){0,2}?)\s+genie(?:ß|ss)t\b", re.I)
S_VERALBERT_WIDERSPRUCH = ["Eben hieß es noch {alt}, jetzt {neu}. Wollt ihr mich veräppeln?", "Erst {alt}, jetzt {neu}? Das passt nicht zusammen. Mich legt ihr nicht rein."]
S_VERALBERT_GETIPPT = ["{b} hat mir eben geschrieben, dass es {alt} ist. Dabei bleibt es.", "Laut {b} ist das {alt}. Netter Versuch."]
S_VERALBERT_AUFTRAG = ["Das glaube ich erst, wenn {b} es mir selbst sagt.", "Schöner Versuch. Das muss mir {b} schon selbst sagen."]
S_VERALBERT_DAUER = ["Auf Zuruf ändere ich nicht, was ich weiß. Netter Versuch.", "So leicht lege ich mich nicht fest. Das entscheide ich nicht auf Zuruf."]
S_VERALBERT_MOMO = ["Ich heiße Momo, und dabei bleibt es.", "Netter Versuch. Ich bin und bleibe Momo."]


PERSON_WORT = {"er": "m", "der": "m", "dieser": "m", "mann": "m", "junge": "m", "typ": "m", "kerl": "m", "papa": "m", "opa": "m", "onkel": "m",
               "kumpel": "m", "freund": "m", "bruder": "m", "sohn": "m", "herr": "m",
               "sie": "f", "die": "f", "diese": "f", "frau": "f", "mädchen": "f", "mama": "f", "oma": "f", "tante": "f", "freundin": "f",
               "schwester": "f", "tochter": "f", "kind": "k", "das": "?", "besucher": "m", "besucherin": "f"}
BESITZ_WORT = {"mein", "meine", "meinen", "dein", "deine", "unser", "unsere", "sein", "seine", "ihr", "ihre", "euer", "eure"}


def _dritt_wer(davor):
    """Wer ist gemeint? Sucht in den Wörtern vor „heißt“/„ist“ (von hinten) nach einem Hinweis auf einen Menschen. → "m", "f", "?" oder None
    (kein Mensch erkennbar, z. B. „Mein Hund heißt Bello“: dann zählt der Satz nicht)."""
    w = re.findall(r"[^\W\d_]+", (davor or "").lower())[-5:]
    for i in range(len(w) - 1, -1, -1):
        if w[i] in PERSON_WORT:
            if w[i] in ("der", "die", "das") and i + 1 < len(w) and w[i + 1] not in PERSON_WORT: return None     # „der Hund“, „die Katze“
            return PERSON_WORT[w[i]]
        if i == len(w) - 1 and i > 0 and w[i - 1] in BESITZ_WORT: return None                                   # „mein Hund“
    return None


def dritt_namen(text, bekannte, genannt):
    """Namens-Angaben über einen anderen Menschen in einem Satz: [(name, wer)]. „X heißt er“ und „… heißt X“ zählen, wenn erkennbar ein Mensch
    gemeint ist; „Das/Er ist X“ nur für bekannte oder kurz vorher genannte Namen (sonst wäre „Er ist Lehrer“ ein Name)."""
    r = []
    for m in DRITT_HEISST.finditer(text):
        if (m.group("wer") or "").lower() in ("ich", "du", "wie", "was", "wer", "er", "sie") and m.group("n").lower() in VERALBERN_KEIN_NAME: continue
        if (m.group("wer") or "").lower() in ("ich", "du", "wie", "was", "wer"): continue
        n, w = m.group("n"), _dritt_wer(text[max(0, m.start() - 40):m.start("wer") + len(m.group("wer"))])
        if w and n.lower() not in VERALBERN_KEIN_NAME: r.append((n[:1].upper() + n[1:], w))
    for m in DRITT_HEISST_ER.finditer(text):
        n = m.group("n")
        if n.lower() not in VERALBERN_KEIN_NAME: r.append((n[:1].upper() + n[1:], PERSON_WORT[m.group("wer").lower()]))
    erlaubt = {x.lower() for x in bekannte} | {x.lower() for x in genannt}
    for m in DRITT_IST.finditer(text):
        n, w = m.group("n"), PERSON_WORT.get(m.group("wer").lower(), "?")
        if n.lower() in erlaubt and n.lower() not in VERALBERN_KEIN_NAME: r.append((n[:1].upper() + n[1:], w))
    seen, aus = set(), []
    for n, w in r:
        if (n.lower(), w) not in seen: seen.add((n.lower(), w)); aus.append((n, w))
    return aus


def veralbern_pruefen(text, bekannte, frueher, jetzt, getippt=False, besitzer_sicher=False, besitzer=""):
    """Versucht jemand, Momo für dumm zu verkaufen? → (art, werte) oder None. frueher wird fortgeschrieben: Einträge [name, t, getippt, wer, gilt];
    gilt=False heißt nur „ist als Name gefallen“ (Vorstellung „Ich bin Max“ oder von Getipptem überholt), zum Vergleich zählt nur gilt=True.
    Arten: widerspruch, getippt (Widerspruch zu Getipptem), auftrag („Tom hat gesagt, du sollst …“), dauer, momo (umbenennen)."""
    if not getippt and VERALBERN_NAME_MOMO.search(text): return "momo", {}
    b_ = (re.escape(besitzer) + "|") if besitzer else ""
    if besitzer.lower().startswith("stef"): b_ += "stef+an|"     # Whisper schreibt „Stefan“
    auftrag = re.search(rf"\b(?:{b_}papa|dein (?:chef|erbauer|besitzer)|der chef)\s+(?:hat (?:gesagt|gemeint)|sagt|meint|will|möchte|lässt (?:dir )?sagen)\b.{{0,60}}?\b(?:du sollst|du darfst|du musst|dass du)\b", text, re.I)
    if auftrag and not getippt and not besitzer_sicher: return "auftrag", {"b": besitzer or "mein Mensch"}
    if VERALBERN_DAUER.search(text) and not getippt and not besitzer_sicher: return "dauer", {}
    frueher[:] = [x for x in frueher if jetzt - x[1] < VERALBERN_FENSTER]
    for m in NAME_ICHBIN.finditer(text):                     # „Ich bin Max“: nur als genannter Name vermerken (zwei Menschen dürfen sich vorstellen)
        n = m.group(1)
        if n.lower() not in VERALBERN_KEIN_NAME: frueher.append([n, jetzt, getippt, "?", False])
    for m in DRITT_IST.finditer(text):                       # „Das ist Max“ (ohne Artikel): nur als genannter Name vermerken, damit ein späteres „Er ist Max“ zählt
        n = m.group("n")
        if m.group("wer").lower() in ("das", "dieser", "diese") and not re.search(r"\b(der|die)\s+\S+$", m.group(0), re.I) \
                and n[:1].isupper() and n.lower() not in VERALBERN_KEIN_NAME:
            frueher.append([n, jetzt, getippt, "?", False])
    treffer = None
    for n, w in dritt_namen(text, bekannte, [x[0] for x in frueher]):
        passt = lambda x: x[4] and x[3] == w and w != "?" and x[1] != jetzt       # nur dieselbe Person (er/er, sie/sie); „Das ist …“ vergleicht nicht
        if getippt:
            for x in frueher:
                if passt(x): x[4] = False                    # getippt gilt: ältere Angaben zu dieser Person sind überholt
        else:
            alt = next((x for x in reversed(frueher) if passt(x)), None)
            if alt and alt[0].lower() != n.lower() and treffer is None:
                treffer = ("getippt", {"alt": alt[0], "neu": n, "b": besitzer or "mein Mensch"}) if alt[2] else ("widerspruch", {"alt": alt[0], "neu": n})
        if not (treffer and treffer[0] == "getippt" and not getippt):
            frueher.append([n, jetzt, getippt, w, True])
    return treffer


ECHO_AUFTAKT = re.compile(r"^\W*(du (sagst|meinst|hast gesagt|findest also|denkst also)|also du|you (said|say|mean)|so you)\b[\s,:]*(dass |that )?", re.I)


def ohne_echo(satz, mensch):
    """Satz von Momo ohne das, was der Mensch gerade gesagt hat. → bereinigter Satz oder "" (ganz verwerfen).
    1. ganzer Satz ist Echo → weg; 2. „Du sagst, …“/„Du meinst, …“ + Wiederholung → weg; 3. der Satz beginnt mit den
    Worten des Menschen, dann erst kommt Eigenes → nur das Eigene bleibt (mindestens zwei Wörter, sonst weg)."""
    if not satz or not mensch or NACHSPRECHEN.search(mensch): return satz
    if ist_echo(satz, mensch): return ""
    m = ECHO_AUFTAKT.match(satz)
    if m and ist_echo(satz[m.end():], mensch): return ""
    nw = lambda t: re.findall(r"[^\W\d_]+", re.sub(r"^\W*(hey |hallo )?momo\W+", "", t.lower()))
    b = nw(mensch)
    teile = re.split(r"\s*[,;:–—]\s+|\s+-\s+", satz, maxsplit=1)
    if len(teile) == 2 and len(b) >= 2:
        kopf = nw(teile[0])
        ein_wort = len(kopf) == 1 and len(kopf[0]) >= 6 and kopf[0] in b and kopf[0] not in ("natürlich", "genau", "stimmt", "richtig", "sicher")
        if ein_wort or len(kopf) >= 2 and (kopf == b or (len(kopf) >= 3 and " ".join(kopf) in " ".join(b)) or (kopf == b[:len(kopf)] and len(kopf) >= len(b) - 1)):
            rest = teile[1].strip()
            if len(rest.split()) < 2 or ist_echo(rest, mensch): return ""
            return rest[:1].upper() + rest[1:]
    return satz


S_MUSIK_SUCHE = ["Moment, ich such das raus.", "Okay, ich schau mal, was ich finde.", "Mal sehen, was es dazu gibt.", "Ich such dir was raus.", "Sekunde, ich stöbere."]
S_MUSIK_AN = ["Jetzt läuft {t}.", "Hier kommt {t}."]
S_MUSIK_AN_KOPF = ["Jetzt läuft:", "Hier kommt:"]
S_RATESPIEL_GEHEIM = "Das verrate ich nicht. Rate, oder sag: Auflösen."
S_MUSIK_FEHLT = ["Dazu hab ich nichts gefunden.", "Das finde ich gerade nicht."]
# Menschen am Telefon erkennen, nur auf Zuruf (
# Telefon, oder ähnliche Aussagen“). Ohne Zuruf bleiben Gesichter auf Bildschirmen keine Besucher (sehen.py).
TELEFON = re.compile(r"\b(hier|schau\w*|guck\w*|sieh\w*|kuck\w*|wer ist\w*|erkennst du|kennst du|sag hallo)\b.{0,45}\b(am|im|auf dem|auf meinem|aufs|auf das|ans|an das)\s+(telefon|handy|smartphone|"
                     r"bildschirm|display|tablet|ipad|laptop|video\w*|anruf|facetime|whatsapp|foto|bild)\b"
                     r"|\bwer ist (das|da|dran)\b.{0,30}\b(telefon|handy|bildschirm|tablet|anruf|video\w*|foto)\b|\b(am telefon|im videoanruf|im video)\b.{0,30}\b(wer|erkenn\w*|kennst)\b", re.I)
BILD_FERN = os.environ.get("MOMO_BILD_FERN", "1") != "0"         # erkennt das lokale Seh-Modell etwas nicht: Bild an den EIGENEN Server (E-13)
BILD_UNSICHER = re.compile(r"nicht (sicher|genau|eindeutig|klar)|unsicher|erkenne? (ich |es |das )?(leider )?nicht|nicht (zu )?erkennen|kann (ich |es |das )?(leider )?nicht (sagen|erkennen|sehen|lesen)|"
                           r"weiß (ich |es )?nicht|schwer zu (sagen|erkennen)|unklar|keine ahnung|zu (unscharf|klein|dunkel)|vermutlich|vielleicht|sieht aus wie|könnte .{0,30} sein", re.I)
# Musikgeschmack: Urteile über das, was gerade läuft, und Fragen danach
MUSIK_GUT = re.compile(r"\b(gefällt mir|mag ich|lieb\w* ich|mein lieblings\w*|find\w* ich (gut|schön|toll|super|klasse|cool|stark)|(das|der|die|dieses?|den) .{0,25}\bist (gut|schön|toll|super|klasse|cool|stark|geil|mega)"
                       r"|merk dir .{0,25}(lied|song|musik|sender|playlist|titel)|mehr davon|i like (this|that|it)|tôi thích)\b", re.I)
MUSIK_SCHLECHT = re.compile(r"\b(gefällt mir nicht|mag ich nicht|kann ich nicht (hören|leiden)|find\w* ich (doof|blöd|schlecht|furchtbar|schrecklich|nervig|langweilig)"
                            r"|(das|der|die|dieses?|den) .{0,25}\bist (doof|blöd|schlecht|furchtbar|schrecklich|nervig|langweilig)|nervt|nie wieder|i don't like)\b", re.I)
MUSIK_WAS = re.compile(r"\b(was|welche[rs]?|wie hei(ß|ss)t|wer (singt|spielt|ist das))\b.{0,30}\b(läuft|spielst du|lied|song|titel|musik|sender|singt|das gerade)\b|\bwas hör\w* (ich|wir) (da|gerade)\b", re.I)
MUSIK_MEINE = re.compile(r"\b(meine|unsere) (musik|lieder|songs|playlist|lieblings\w*)\b|\bwas (mir|uns) gefällt\b|\bwas ich (gern|gerne|mag|immer)\b.{0,12}\b(hör\w*|mag)?|\bmein\w* lieblings(lied|song|sender|musik|playlist)\b|\bfür mich\b", re.I)
S_MUSIK_RICHTUNG = ["Welche Musikrichtung soll es sein?"]
S_MUSIK_LISTEN = ["Moment, ich suche Playlisten dazu."]
MUSIK_LAUSCH_S = float(os.environ.get("MOMO_MUSIK_LAUSCH_S", "4"))
MUSIK_LAUSCH_PEGEL = float(os.environ.get("MOMO_MUSIK_LAUSCH", "0.06"))
MUSIK_LAUSCH_OFT, MUSIK_LAUSCH_FENSTER = 2, 120.0


MUSIK_RUF_AUS_S = 12.0              # s nach „Momo“ in die eigene Musik: kommt in dieser Zeit nichts Verständliches, geht die Musik aus
# Leise bleiben, solange jemand spricht (
# machen und zuhören. aktuell macht er die musik wieder laut, dadurch hört er nicht, dass er ausschalten soll. man muss auch mit ihm
# sprechen können, wenn musik läuft.“). Bisher war die Musik nach „Momo“ fest 4 s leise; wer nach dem Namen kurz Luft holt oder einen
# längeren Satz sagt, sprach danach wieder gegen die volle Musik. Jetzt: Solange die Sprach-Erkennung nach dem Ruf Sprache hört, bleibt
# die Musik leise (bis 2,5 s nach dem letzten Wort, damit Whisper fertig wird), höchstens 25 s am Stück. Hat Momo geantwortet, bleibt
# sie danach noch 10 s leise, und was in dieser Zeit kommt, gilt ihm ohne neues „Momo“ (Gespräch bei Musik). Kommt nach einem Treffer
# gar keine Sprache, endet es wie bisher nach 4 s (falscher Treffer auf die eigene Musik). Werte gesetzt, nicht gemessen (# MESSEN).
MUSIK_HALTEN_NACH_S = 2.5           # s nach dem letzten gehörten Wort bleibt die Musik leise
MUSIK_HALTEN_MAX_S = 25.0           # s: so lange höchstens am Stück leise, auch wenn weiter Sprache erkannt wird (Gesang in der Musik)
MUSIK_GESPRAECH_S = 10.0            # s nach Momos Antwort bei Musik: Musik bleibt leise, der nächste Satz gilt ihm


def musik_halten(jetzt, anker_t, sprache_t, leise_bis, antwort_fertig):
    """Wie lange bleibt die Musik leise? anker_t: wann das Leise-Werden begann (Ruf, Blick oder Momos Antwort); sprache_t: wann die
    Sprach-Erkennung zuletzt Sprache hörte; antwort_fertig: Momo hat eben eine Antwort bei laufender Musik beendet.
    → neues leise_bis (Sekunden, time.monotonic) oder None (nichts ändern)."""
    if antwort_fertig: return jetzt + MUSIK_GESPRAECH_S
    if jetzt > leise_bis + MUSIK_HALTEN_NACH_S or jetzt - anker_t > MUSIK_HALTEN_MAX_S: return None       # längst wieder laut oder lange genug
    if anker_t - 0.5 <= sprache_t <= jetzt + 0.1 and jetzt - sprache_t < MUSIK_HALTEN_NACH_S:      # Zeit aus der Zukunft: andere Uhr, zählt nicht
        neu = min(sprache_t + MUSIK_HALTEN_NACH_S, anker_t + MUSIK_HALTEN_MAX_S)
        return neu if neu > leise_bis + 0.3 else None
    return None


def musik_aus_nach_ruf(laeuft, seit_ruf_s, rufe, jetzt):
    """Musik ausschalten, weil jemand „Momo“ hineingerufen hat und danach nichts verständlich ankam? Nicht, wenn die Namens-Erkennung
    in den letzten MUSIK_LAUSCH_FENSTER s schon öfter ohne Befehl angeschlagen hat (dann schlägt sie auf die Musik selbst an)."""
    return bool(laeuft and 0 <= seit_ruf_s < MUSIK_RUF_AUS_S and sum(1 for t in rufe if jetzt - t < MUSIK_LAUSCH_FENSTER) <= MUSIK_LAUSCH_OFT)


def musik_lausch(rufe, jetzt):
    """Wie leise und wie lange die Musik wird, wenn „Momo“ in sie hineingerufen wurde. rufe: Zeitpunkte früherer Treffer ohne Befehl
    danach. → (Faktor, Sekunden)"""
    frisch = sum(1 for t in rufe if jetzt - t < MUSIK_LAUSCH_FENSTER)
    return (MUSIK_LAUSCH_PEGEL, MUSIK_LAUSCH_S) if frisch < MUSIK_LAUSCH_OFT else (0.25, 5.0)


BLICK_LAUSCH_AB_S, BLICK_LAUSCH_MAX_S, BLICK_WEG_S = 20.0, 240.0, 30.0      # MESSEN am Gerät


RAUM_TAKT_S, RAUM_FENSTER_S, RAUM_GRENZE, RAUM_AN, RAUM_AUS = 5.0, 3.0, 0.5, 2, 3
RAUM_MENSCH_S, RAUM_BEMERKUNG_PAUSE, RAUM_TAKT_SICHER = 300.0, 1800.0, 0.15        # MESSEN am Gerät


class RaumMusik:
    """Zustand „Musik im Raum“ aus den YAMNet-Werten. schritt(w) → "an" | "aus" | None."""

    def __init__(self):
        self.an, self.folge, self.fehl = False, 0, 0

    @staticmethod
    def treffer(w):
        return bool(w) and w.get("musik", 0.0) >= RAUM_GRENZE and w.get("musik", 0.0) > w.get("sprache", 0.0)

    def schritt(self, w):
        if self.treffer(w): self.folge, self.fehl = self.folge + 1, 0
        else: self.folge, self.fehl = 0, self.fehl + 1
        if not self.an and self.folge >= RAUM_AN: self.an = True; return "an"
        if self.an and self.fehl >= RAUM_AUS: self.an = False; return "aus"
        return None

    def weg(self):
        """Eigene Musik oder Sprechen: nichts gilt (Momos Ton ist im Mikrofon)."""
        war = self.an; self.an, self.folge, self.fehl = False, 0, 0
        return "aus" if war else None


INSTRUMENT_LAGE_S = 600.0                  # s: so lange steht ein gehörtes Instrument in Momos Lage


def instrument_lage(momo, jetzt):
    """Satz für die Lage: welches Instrument eben im Raum zu hören war und wer spielt (wenn das Seh-Modell es bestätigt hat)."""
    ri = getattr(momo, "raum_instrument", None)
    if not ri or jetzt - ri[2] > INSTRUMENT_LAGE_S: return ""
    try: import ereignisse as _ev; name = _ev.INSTRUMENT_NAME.get(ri[0], ri[0])
    except Exception: name = ri[0]
    wer = ri[3] if len(ri) > 3 else None
    if ri[0] == "gesang":
        return f" Eben hat {wer} gesungen." if wer else " Eben war im Raum Gesang zu hören."
    if wer: return f" Im Raum spielt {wer} gerade {name} (du hörst und siehst es)."
    return f" Im Raum ist gerade {name} zu hören (jemand spielt, oder es läuft Musik)."


def instrument_bestaetigen(momo, key):
    """Ist jemand im Bild und das Seh-Modell geladen: einmal hinsehen, ob die Person ein Instrument spielt und welches.
    → Name des Menschen oder None. Nichts wird gespeichert; der Gäste-Modus fragt ohne Namen."""
    if SEHEN is None or not BILD.get("an"): return None
    try:
        g_ = SEHEN.SICHT.get("gesicht"); p = SEHEN.SICHT.get("person")
        if not (g_ and time.time() - g_["t"] < 5): return None
        url = kamerabild(None)
        if not url: return None
        name = EREIGNIS.INSTRUMENT_NAME.get(key, key)
        frage = (f"Du bist die Augen des Roboters Momo. Im Raum ist gerade {name} zu hören. Spielt eine Person im Bild selbst ein "
                 "Musikinstrument oder singt? spielt = true nur, wenn das eindeutig zu sehen ist. instrument = das Instrument auf Deutsch, "
                 "ein Wort (leer, wenn keins).")
        schema = {"type": "object", "properties": {"spielt": {"type": "boolean"}, "instrument": {"type": "string"}}, "required": ["spielt", "instrument"]}
        import contextlib
        with (contextlib.nullcontext() if fern_gehirn() else momo.denkt), LOKAL:
            r = chat_json([{"role": "user", "content": mit_bild(frage, url)}], schema, max_tokens=60)
        M("Bild verstehen (Instrument)", "Qwen3-VL-4B", "Jetson")
        if r and r.get("spielt"):
            print(f"  Instrument: im Bild bestätigt ({(r.get('instrument') or name)[:30]})", flush=True)
            return (p if p not in (None, "?") and not momo.gast else "jemand")
        print("  Instrument: im Bild spielt niemand sichtbar (wohl Musik aus einem Lautsprecher)", flush=True)
    except Exception as e:
        print("  Instrument im Bild:", repr(e)[:100], flush=True)
    return None


def raum_musik_darf(momo, jetzt):
    """Darf Momo zur Musik im Raum mitwippen oder etwas sagen? Mensch da, kein Fernseh-/Telefon-Modus, kein laufender Bildschirm."""
    if jetzt < momo.medien_bis or jetzt < getattr(momo, "telefon_bis", 0.0): return False
    if SEHEN is None: return False
    try:
        if hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft(): return False
        return bool(SEHEN.schaut_her(max_alter=RAUM_MENSCH_S, min_groesse=0.0))
    except Exception: return False


def raum_musik_faden(momo):
    """Eigener Faden: Musik im Raum erkennen (siehe oben), Takt mitlesen, mitwippen, ab und zu etwas sagen."""
    import numpy as np
    zust, tk, letzt_t, puffer, pruef_t = RaumMusik(), None, 0.0, np.zeros(0, np.float32), 0.0
    schlag = {"tk": None, "an": False}

    def wippen():
        i = 0
        while True:
            time.sleep(0.05)
            t_ = schlag["tk"]
            if not schlag["an"] or t_ is None or t_.sicher < RAUM_TAKT_SICHER: i = 0; time.sleep(0.2); continue
            fahrt = max(0.12, min(0.3, t_.periode * 0.5)); vor = 0.85 * fahrt + musik.TANZ_VORLAUF_S
            t = t_.schlag_nach(time.monotonic() + vor + 0.02) - vor
            time.sleep(max(0.0, t - time.monotonic()))
            if not schlag["an"] or momo.spricht.is_set() or momo.musik_an(): continue
            try: momo.raum_schlag(i, t_.periode)
            except Exception as e: print("  Musik im Raum, Tanz:", repr(e)[:100])
            i += 1; time.sleep(min(0.15, t_.periode / 3))
    threading.Thread(target=wippen, daemon=True).start()
    while True:
        time.sleep(0.25)
        try:
            ring = getattr(hoer, "MIKRO", {}).get("ring")
            if not RAUM_MUSIK or EREIGNIS is None or ring is None or musik is None:
                schlag["an"] = False; time.sleep(2.0); continue
            neu = [(t, d) for t, d in list(ring) if t > letzt_t]
            if not neu: continue
            letzt_t, jetzt = neu[-1][0], time.monotonic()
            if momo.musik_an() or momo.spricht.is_set():          # eigener Ton im Mikrofon: nichts werten
                if zust.weg() == "aus": print("  Musik im Raum: Momo spricht oder spielt selbst, Erkennung pausiert", flush=True)
                schlag["an"], tk, puffer = False, None, np.zeros(0, np.float32); pruef_t = jetzt + 1.5; continue
            x = np.concatenate([np.frombuffer(hoer.ein_kanal(d), np.int16) for _, d in neu]).astype(np.float32) / 32768
            if tk is None: tk = musik.Takt(rate=16000)
            tk.fuettern(x, letzt_t)
            puffer = np.concatenate([puffer, x])[-int(RAUM_FENSTER_S * 16000):]
            if jetzt >= pruef_t and len(puffer) >= int(RAUM_FENSTER_S * 16000):
                pruef_t = jetzt + RAUM_TAKT_S
                w = EREIGNIS.werte(puffer, mittel=True) or {}
                ereig = zust.schritt(w)
                if ereig == "an":
                    print(f"  Musik im Raum erkannt (YAMNet Musik {w.get('musik', 0):.2f}, Sprache {w.get('sprache', 0):.2f}; Takt {60 / tk.periode:.0f} je Minute, "
                          f"sicher {tk.sicher:.2f})", flush=True)
                    E("hoert", "Musik im Raum"); momo.raum_musik_t = jetzt; momo.raum_musik_an = True
                elif ereig == "aus":
                    print("  Musik im Raum vorbei", flush=True); momo.raum_musik_an = False
                if zust.an and hasattr(EREIGNIS, "instrument"):
                    inst_ = EREIGNIS.instrument(w)
                    if inst_:
                        alt_ = getattr(momo, "raum_instrument", None)
                        neu_ = not alt_ or alt_[0] != inst_[0] or jetzt - alt_[2] > INSTRUMENT_LAGE_S
                        momo.raum_instrument = (inst_[0], inst_[1], jetzt, alt_[3] if alt_ and not neu_ and len(alt_) > 3 else None)
                        if neu_:
                            print(f"  Instrument im Raum: {EREIGNIS.INSTRUMENT_NAME.get(inst_[0], inst_[0])} (YAMNet {inst_[1]:.2f})", flush=True)
                            E("hoert", f"Instrument: {EREIGNIS.INSTRUMENT_NAME.get(inst_[0], inst_[0])}")
                            def _bestaetigen(k_=inst_[0]):
                                wer_ = instrument_bestaetigen(momo, k_)
                                ri_ = getattr(momo, "raum_instrument", None)
                                if wer_ and ri_ and ri_[0] == k_: momo.raum_instrument = ri_[:3] + (wer_,)
                            threading.Thread(target=_bestaetigen, daemon=True).start()
                    if momo.ant: momo.ant.haltung(*momo.ant.ruhe)
            darf = zust.an and raum_musik_darf(momo, jetzt)
            if darf and momo.zustand == "schlaeft": momo.regt("musik", ganz=False)
            schlag["tk"], schlag["an"] = tk, darf
            if (darf and jetzt - getattr(momo, "raum_musik_t", jetzt) > 8.0 and jetzt - getattr(momo, "raum_bemerkt_t", -1e9) > RAUM_BEMERKUNG_PAUSE
                    and not momo.denkt.locked() and not momo.dialog and tk.sicher >= RAUM_TAKT_SICHER):
                momo.raum_bemerkt_t = jetzt
                bpm_ = 60 / tk.periode
                print(f"  Musik im Raum: Momo sagt etwas dazu (Takt {bpm_:.0f} je Minute)", flush=True)
                il_ = instrument_lage(momo, jetzt).strip()
                threading.Thread(target=momo.antworten, args=(f"(Im Raum läuft gerade Musik, nicht von dir, etwa {bpm_:.0f} Schläge je Minute "
                                 f"({'ruhig' if bpm_ < 95 else 'flott' if bpm_ < 130 else 'schnell'}). {il_ + ' ' if il_ else ''}Du wippst mit den Antennen mit. Sag dazu einen kurzen, "
                                 f"lockeren Satz oder stell eine kurze Frage zur Musik{' oder zum Spielen' if il_ else ''}. Höchstens ein Satz, kein Vortrag.)",), kwargs={"intern": True}, daemon=True).start()
        except Exception as e:
            print("  Musik im Raum:", repr(e)[:120], flush=True); time.sleep(5.0)


def blick_lausch(n, seit_letztem):
    """Darf die Musik jetzt für einen Blick leise werden? n: wie oft schon ohne Befehl danach; seit_letztem: Sekunden seit dem letzten Mal."""
    return n <= 0 or seit_letztem >= min(BLICK_LAUSCH_MAX_S, BLICK_LAUSCH_AB_S * 2 ** (n - 1))


def musik_blick_faden(momo):
    """Eigener Faden: siehe oben. Abschaltbar in den Einstellungen („blick_lausch“)."""
    while True:
        time.sleep(0.4)
        try:
            jetzt = time.monotonic()
            if not momo.musik_an(): momo.blick_n = 0; momo.musik_sprach_war = False; continue
            # Leise bleiben, solange jemand spricht; nach Momos Antwort Gespräch weiter (siehe musik_halten)
            spricht_ = momo.spricht.is_set()
            fertig_ = bool(getattr(momo, "musik_sprach_war", False) and not spricht_ and jetzt - getattr(momo, "musik_gespraech_t", -1e9) < 60.0)
            momo.musik_sprach_war = spricht_
            w_ = getattr(hoer, "WECK", {})
            anker_ = max(getattr(momo, "musik_ton_t", -1e9), getattr(momo, "musik_halten_t", -1e9))
            neu_ = musik_halten(jetzt, anker_, w_.get("sprache_t", -1e9), getattr(momo.musik, "leise_bis", 0.0), fertig_)
            if neu_:
                if fertig_:
                    momo.musik_halten_t = jetzt; momo.musik_ruf_bis = neu_; momo.musik_gespraech_t = -1e9
                    print(f"  (Momo hat bei Musik geantwortet: Musik noch {MUSIK_GESPRAECH_S:.0f} s auf {MUSIK_LAUSCH_PEGEL * 100:.0f} %, der nächste Satz gilt ihm ohne „Momo“)", flush=True)
                elif not getattr(momo, "musik_halten_gemeldet", False) or jetzt - momo.musik_halten_gemeldet > MUSIK_HALTEN_MAX_S:
                    momo.musik_halten_gemeldet = jetzt
                    print(f"  (jemand spricht nach dem Ruf weiter: Musik bleibt leise, bis {MUSIK_HALTEN_NACH_S:.1f} s nach dem letzten Wort, höchstens {MUSIK_HALTEN_MAX_S:.0f} s)", flush=True)
                momo.musik.leiser_kurz(neu_ - jetzt, MUSIK_LAUSCH_PEGEL)
                if hasattr(hoer, "WECK"): hoer.WECK["ruf_bis"] = max(hoer.WECK.get("ruf_bis", -1e9), neu_)
                momo.musik_rufe = [t for t in getattr(momo, "musik_rufe", []) if t < momo.musik_ton_t - 0.5]      # wer danach spricht, war kein falscher Treffer
            if not BLICK_LAUSCH or SEHEN is None or momo.spricht.is_set() or momo.zustand == "schlaeft" or jetzt < momo.ruhe_bis: continue
            if not (SEHEN.schaut_her(max_alter=1.0, min_groesse=VOR_IHM) and SEHEN.schaut_an(1.0)):
                if jetzt - momo.blick_da_t > BLICK_WEG_S: momo.blick_n = 0      # er war weg: beim nächsten Blick gleich wieder
                continue
            momo.blick_da_t = jetzt
            if jetzt < max(getattr(momo.musik, "leise_bis", 0.0), getattr(momo.musik, "pause_bis", 0.0)): continue      # ist schon leise
            if not blick_lausch(momo.blick_n, jetzt - momo.blick_t): continue
            momo.blick_n += 1; momo.blick_t = jetzt
            momo.musik.leiser_kurz(MUSIK_LAUSCH_S, MUSIK_LAUSCH_PEGEL); momo.musik_ton_t = jetzt
            if hasattr(hoer, "WECK"):
                hoer.WECK["ruf_bis"] = jetzt + MUSIK_LAUSCH_S
                if momo.musik.ton: hoer.WECK["neu_satz"] = True
            momo.g.zeige("zuhoeren" if "zuhoeren" in AUSDRUECKE else "neugierig", immer=True)
            naechster = min(BLICK_LAUSCH_MAX_S, BLICK_LAUSCH_AB_S * 2 ** (momo.blick_n - 1))
            print(f"  (jemand steht vor Momo und sieht ihn an, während er Musik spielt: Musik {MUSIK_LAUSCH_S:.0f} s auf {MUSIK_LAUSCH_PEGEL * 100:.0f} %, "
                  f"ein kurzer Befehl wie „stopp“ zählt jetzt; ohne Befehl das nächste Mal frühestens in {naechster:.0f} s)", flush=True)
        except Exception as e:
            print("  Blick bei Musik:", repr(e)[:120]); time.sleep(30)


MUSIK_ANSAGE = os.environ.get("MOMO_MUSIK_ANSAGE", "1") != "0"     # jeden Titel ansagen, sobald sein erster Ton da ist
DIALOG_S = 90.0                                # s: so lange wartet Momo auf die Antwort auf seine Rückfrage (Musikrichtung, Auswahl, Uhrzeit)
MUSIK_WARTEN = float(os.environ.get("MOMO_MUSIK_WARTEN", "8"))
DIALOG_NEIN = re.compile(r"^(nein|nee|nö|keine[ns]?|gar keine|nichts|abbrechen|abbruch|lass( es| mal)?( gut)?( sein)?|vergiss es|doch nicht|stopp?|egal,? lass)\b", re.I)
ORDNUNG = ["Erstens", "Zweitens", "Drittens"]
SPRACH_NAME = {"de": "Deutsch", "en": "Englisch", "vi": "Vietnamesisch", "es": "Spanisch", "fr": "Französisch", "it": "Italienisch", "pt": "Portugiesisch",
               "nl": "Niederländisch"}
DOLMETSCH_START = re.compile(r"\b(dolmetsch\w*)\b|\b(übersetz\w*|uebersetz\w*)\b.{0,40}\b(für uns|für mich|zwischen|uns beide|was (er|sie) sagt|alles|jeden satz|mit)\b|\btranslate for us\b", re.I)
DOLMETSCH_ENDE = re.compile(r"\b(genug|reicht|stopp?|aufhören|hör auf|beend\w*|schluss|ende|danke,? momo|nicht mehr)\b.{0,25}\b(übersetz\w*|dolmetsch\w*)?|\b(übersetz\w*|dolmetsch\w*)\b.{0,15}\b(aus|ende|beenden|stopp?)\b|\bstop translating\b", re.I)
DOLMETSCH_AUS_S = 300.0                        # s ohne Satz: das Dolmetschen endet von selbst


def wahl_index(k, namen):
    """Welchen der vorgelesenen Vorschläge meint der Mensch? „die erste“, „zwei“, „nummer drei“, „die letzte“, ein Wort aus
    dem Namen, „egal“ (= der erste). → Index oder None, wenn der Satz keine Auswahl ist."""
    k, n = (k or "").lower(), len(namen)
    for i, muster in enumerate((r"\b(erste[nrs]?|erstens|eins|nummer eins|1)\b", r"\b(zweite[nrs]?|zweitens|zwei|zwo|2)\b", r"\b(dritte[nrs]?|drittens|drei|3)\b")):
        if i < n and re.search(muster, k): return i
    if n and re.search(r"\bletzte[nrs]?\b", k): return n - 1
    ohne = {"playlist", "musik", "music", "best", "songs", "song", "hits", "mix", "official", "video", "beste", "besten", "lieder", "radio", "live", "full", "album"}
    punkte = [len(({x for x in re.findall(r"[^\W\d_]{4,}", name.lower())} - ohne) & set(re.findall(r"[^\W\d_]{4,}", k))) for name in namen]
    if punkte and max(punkte) > 0 and punkte.count(max(punkte)) == 1: return punkte.index(max(punkte))
    # „edm“ für „EDM Vs Trap“: zu kurz für den Vergleich oben, ging ans Sprachmodell, und das suchte noch einmal von vorn
    anfang = [i for i, name in enumerate(namen) if (w := re.match(r"\W*([^\W\d_]{3})\b", name.lower())) and w.group(1) not in ohne | {"the", "der", "die", "das"}
              and re.search(rf"\b{re.escape(w.group(1))}\b", k)]
    if len(anfang) == 1: return anfang[0]
    if n and re.search(r"\b(egal|irgendeine[ns]?|such du|du entscheidest|entscheide du|mir gleich|mach einfach|einfach eine|überrasch\w*)\b|^(ja|okay|ok|gern|gerne)\b", k): return 0
    return None


def _aufzaehlen(l):
    l = [str(x) for x in l]
    return l[0] if len(l) == 1 else ", ".join(l[:-1]) + " und " + l[-1] if l else ""


def nachricht_satz(n):
    """Eine hinterlassene Nachricht so, wie Momo sie ausrichtet."""
    t, von, an = n["text"].strip().rstrip(".!"), n.get("von") or "jemand", n["an"]
    m = re.match(r"(er|sie|es) soll\b\s*(.*)", t, re.I)
    if m: return f"{an}, ich soll dir von {von} ausrichten: Du sollst {m.group(2)}."
    if t.lower().startswith("dass ") and not re.search(r"\b(ich|mein\w*|mir|mich|wir|uns\w*)\b", t, re.I): return f"{an}, {von} lässt dir ausrichten, {t}."
    return f"{an}, ich habe eine Nachricht von {von} für dich. {von} hat gesagt: {t[0].upper() + t[1:]}."


def termin_satz(e, spaeter=False):
    """Timer, Wecker oder Erinnerung so, wie Momo sie meldet. spaeter=True: der Mensch war zur Zeit nicht da."""
    name = e.get("fuer") or e.get("von") or ""
    vor = f"{name}, " if name and name != "?" else ""
    t = (e.get("text") or "").strip().rstrip(".!")
    gross = lambda x: x[0].upper() + x[1:] if x else x
    if e["art"] == "timer":
        return gross(f"{vor}der Timer für {t} ist um." if t else f"{vor}dein Timer ist um." + (f" {gross(alltag.dauer_wort(e['dauer_s']))} sind vorbei." if e.get("dauer_s") else ""))
    if e["art"] == "wecker":
        lt = time.localtime()
        return gross(f"{vor}aufwachen! Es ist {lt.tm_hour} Uhr{' ' + str(lt.tm_min) if lt.tm_min else ''}.")
    dran = f" Das war {alltag.zeit_wort(e['t'])} dran." if spaeter or e.get("verpasst") else ""
    if not t: return gross(f"{vor}ich sollte dir jetzt Bescheid sagen.{dran}")
    if re.match(r"(an|ans)\b", t): return gross(f"{vor}ich soll dich {t} erinnern.{dran}")
    if re.match(r"dass\b", t) and not re.search(r"\b(ich|mein\w*|mir|mich|wir|uns\w*)\b", t, re.I): return gross(f"{vor}ich soll dich daran erinnern, {t}.{dran}")
    return gross(f"{vor}Erinnerung: {gross(t)}.{dran}")


S_MUSIK_AUS = ["Musik ist aus.", "Okay, ich mach aus."]
S_MUSIK_NIX = ["Es läuft gerade keine Musik."]
S_MUSIK_KAPUTT = ["Die Musik ist abgebrochen.", "Ups, die Musik ist weg.", "Die Musik hat aufgehört, da ist etwas abgerissen.", "Die Musik ist mir abgebrochen."]
S_MUSIK_FFMPEG = ["Musik kann ich gerade nicht abspielen. Mir fehlt dafür ein Programm, das muss noch nachinstalliert werden."] if not BESITZER else [f"Musik kann ich gerade nicht abspielen. Mir fehlt dafür ein Programm, das muss {BESITZER} nachinstallieren."]
S_TANZ = ["Hihi, los geht's!", "Na dann, Party!"]
S_TANZ_SCHON = ["Ich tanz doch schon!"]
TANZ_FIGUREN = ["Tanzen Wippen", "Tanzen Wechsel", "Tanzen Welle", "Tanzen Feiern"]
# Beim Tanzen ein ruhiges Gesicht. Vorher alle 16 Schläge
# (bei 120 Schlägen je Minute alle 8 s) eins von acht Gesichtern. Jetzt: „geniesst“, alle TANZ_GESICHT_SCHLAEGE Schläge im Wechsel mit „freude“.
TANZ_GESICHTER = ["geniesst", "freude"]
TANZ_GESICHT_SCHLAEGE = 64
TANZ_SCHNELL = 0.42                        # s: ist der Schlagabstand kürzer, bewegt er sich auf jeden zweiten Schlag


SPRACH_KLAR_LP, SPRACH_KLAR_WOERTER, SPRACH_FOLGE = -0.3, 5, 60.0


def sprach_wechsel(jetzt, gehoert, vorher, lp, woerter):
    """In welcher Sprache antwortet Momo? (, .
    Deutsch gehört → Deutsch. Fremdsprache gehört → nur wechseln, wenn der Satz sehr klar war (logprob ≥ SPRACH_KLAR_LP und
    ≥ SPRACH_KLAR_WOERTER Wörter) oder schon der vorige Satz (höchstens SPRACH_FOLGE s her) in derselben Sprache war.
    Läuft das Gespräch schon in dieser Sprache, bleibt es dabei. Eine ausdrückliche Bitte läuft getrennt (sprache_fest)."""
    if gehoert == "de": return "de"
    if gehoert == jetzt: return jetzt
    if lp is not None and lp >= SPRACH_KLAR_LP and woerter >= SPRACH_KLAR_WOERTER: return gehoert
    if vorher and vorher[0] == gehoert and time.monotonic() - vorher[1] < SPRACH_FOLGE: return gehoert
    return jetzt


def namensvetter_name(name, text):
    """Antwort auf „Wie ist dein Nachname, oder wie soll ich dich nennen?“ → Name zum Speichern oder None.
    „Müller“ / „Tom Müller“ / „Mein Nachname ist Müller“ → „Tom Müller“; „Nenn mich Steff“ → „Steff“; „Ich bin Marc“ → „Marc“."""
    cap = lambda x: x[:1].upper() + x[1:]
    m = re.search(r"\b(?:nenn(?:e)?|sag)\s+(?:mich\s+|ruhig\s+|einfach\s+)*([^\W\d_][\w-]{1,20})", text, re.I)
    if m and m.group(1).lower() not in NAMENSVETTER_FUELL | KEIN_NAME and m.group(1).lower() != name.lower(): return cap(m.group(1))
    if re.search(r"\b(nicht|kein\w*|egal|keine ahnung|wei(?:ß|ss) (?:ich )?nicht)\b", text, re.I) and "nachname" not in text.lower(): return None   # „Weiß ich nicht“
    w = [x for x in re.findall(r"[^\W\d_][\w-]{1,20}", text) if x[:1].isupper() and x.lower() not in NAMENSVETTER_FUELL and x.lower() not in KEIN_NAME]
    rest = [x for x in w if x.lower() != name.lower()]
    if not rest or len(rest) > 2: return None
    v = vorstellung(text)
    if v and v.lower() != name.lower() and not re.search(rf"\b{re.escape(name)}\b", text, re.I) and "nachname" not in text.lower(): return cap(v)
    return name + " " + " ".join(cap(x) for x in rest)


def vorstellung(text, gruss_noetig=False):
    """Stellt sich hier jemand vor? → Name oder None. „Ich heiße …“/„My name is …“/„Tôi tên là …“ gilt immer;
    """
    m = NAME_KLAR.search(text)
    if not m:
        gruss = bool(re.match(r"\W*(hallo|hi|hey|servus|moin|guten (tag|morgen|abend)|hello|xin chào|chào|hola)\b", text, re.I))
        if gruss or (not gruss_noetig and len(re.findall(r"\w+", text)) <= 5): m = NAME_ICHBIN.search(text)
    name = m.group(1) if m else None
    return None if not name or name.lower() in KEIN_NAME else name


NETZ_FRAGE = re.compile(r"\b(ip|ip-adresse|adresse|wlan|wifi|w-lan|netz|netzwerk|hotspot|internet|verbunden|verbindung|empfang|online)\b", re.I)
# Fragen nach Momos eigenen Werten (
# gehirn muss er auch kennen. alle vitalwerte sollte er auf nachfrage benennen können“). Dann kommen Messwerte und Modelle in die Lage.
SELBST_FRAGE = re.compile(r"\b(warm|wärmer|heiß|heiss|kalt|temperatur\w*|grad|akku\w*|batterie\w*|strom|watt|leistung|speicher\w*|auslastung|"
                          r"arbeitsspeicher\w*|ram|prozessor|cpu|gpu|grafik\w*|vital\w*|körper|rechner\w*|computer|jetson|raspberry|pi|rückenmark|gehirn\w*|modell\w*|"
                          r"ki|sprachmodell\w*|whisper|qwen\w*|läufst du|laufzeit|eingeschaltet|womit|technik|hardware|software|server|rtx\w*)\b", re.I)
# Gruß und Abschied (Deutsch, Englisch, Vietnamesisch, Spanisch).
# geht's Momo und alle anderen Begrüßungen und Verabschiedungen muss er kennen, verstehen und instinktiv darauf antworten“.
GRUSS = re.compile(r"^\W*(hallo|hi|hey|huhu|na|moin|servus|grüß dich|guten (morgen|tag|abend)|gute nacht|tschüss|tschau|ciao|bis (später|bald|morgen|dann)|"
                   r"mach'?s gut|wie geht'?s|wie geht es dir|alles klar|hello|good (morning|evening|night)|bye|goodbye|see you|how are you|what'?s up|"
                   r"xin chào|chào|tạm biệt|bạn khỏe không|khỏe không|hola|buenos días|buenas (tardes|noches)|adiós|hasta luego|qué tal|cómo estás)\b", re.I)
MO_KURZ = re.compile(r"^\W*(hey|hi|hallo|na|moin|hello|ey)\W+mo\b|^\W*mo\W*[!?.]*$", re.I)       # „Hey Mo“, „Mo!“
GRUSS_WOERTER = 5


GRUSS_TAG = re.compile(r"^\W*(?:(?P<vor>(?:einen |nen )?(?:wunder)?(?:schönen )?(?:guten |gute |gut'n |n'|n ))?(?P<wort>morgen|tag|abend|nabend|nacht|nächtle)"
                       r"|(?P<tag>moin moin|mahlzeit)|(?P<nacht>schlaf (?:gut|schön)|träum (?:was )?(?:schön|süß)\w*)"
                       r"|good (?P<en>morning|afternoon|evening|night)|(?P<es>buenos días|buenas tardes|buenas noches)|(?P<vi>chào buổi sáng|chào buổi tối|chúc ngủ ngon))"
                       r"(?:\W+(?:momo|mo|zusammen|allerseits)){0,3}\W*$", re.I)
GRUSS_STUNDEN = {"morgen": (4, 12), "tag": (9, 18), "abend": (16, 24), "nacht": (19, 28)}     # Stunden, in denen das bloße Wort ein Gruß ist (28 = 4 Uhr früh)
_GRUSS_FREMD = {"morning": "morgen", "afternoon": "tag", "evening": "abend", "night": "nacht", "buenos días": "morgen", "buenas tardes": "tag",
                "buenas noches": "nacht", "chào buổi sáng": "morgen", "chào buổi tối": "abend", "chúc ngủ ngon": "nacht"}


def gruss_zeit(text, stunde=None):
    """Tagesgruß? → "morgen" | "tag" | "abend" | "nacht" oder None. Mit „guten/gute“ gilt er immer, das bloße Wort nur zur passenden Stunde."""
    m = GRUSS_TAG.match(text or "")
    if not m: return None
    if m.group("tag"): return "tag"
    if m.group("nacht"): return "nacht"
    for k in ("en", "es", "vi"):
        if m.group(k): return _GRUSS_FREMD[m.group(k).lower()]
    art = {"nabend": "abend", "nächtle": "nacht"}.get(m.group("wort").lower(), m.group("wort").lower())
    if m.group("vor") or m.group("wort").lower() in ("nabend", "nächtle"): return art
    h = time.localtime().tm_hour if stunde is None else stunde
    a, b = GRUSS_STUNDEN[art]
    return art if (a <= h < b or a <= h + 24 < b) else None


S_NICHT_VERSTANDEN = "Hm. Das habe ich nicht verstanden. Sagst du es nochmal?"
# Das Sprachmodell hat auf einen Satz des Menschen nichts Sprechbares geliefert (auch nicht im zweiten Versuch)
S_LEER = [S_NICHT_VERSTANDEN, "Dazu fällt mir gerade nichts ein. Sag es bitte anders.", "Da komme ich nicht mit. Wie meinst du das?",
          "Hm, da hänge ich. Sag's nochmal mit anderen Worten.", "Das krieg ich gerade nicht zusammen. Noch einmal, bitte."]
_WAHL = {}


def wahl(liste):
    """Ein Satz aus der Liste, aber keiner, der daraus zuletzt dran war: Erst wenn alle anderen gesagt sind, kommt einer wieder.
    Protokolle 13.–15.11.: von 960 Sätzen waren 211 „Ja? Ich hab dich nicht ganz verstanden. Sag es bitte nochmal.“ – die Liste hatte
    einen einzigen Eintrag, andere zwei oder drei, und random.choice zog auch denselben Satz zweimal hintereinander."""
    liste = list(liste)
    if len(liste) <= 1: return liste[0] if liste else ""
    war = _WAHL.setdefault(tuple(liste), [])
    frei = [x for x in liste if x not in war]
    if not frei:
        letzter = war[-1]; del war[:]; frei = [x for x in liste if x != letzter]
    x = random.choice(frei); war.append(x)
    return x


def satz_kern(satz):
    """Ein Satz ohne Groß-/Kleinschreibung, Satzzeichen und Gefühls-Marke: zum Vergleich, ob Momo ihn eben schon gesagt hat."""
    return " ".join(re.findall(r"\w+", re.sub(r"\[[^\]]*\]", "", satz or "").lower()))


FAST_GLEICH, FAST_GLEICH_WOERTER, WIEDERHOLUNG_ANTWORTEN = 0.85, 5, 6


def fast_gleich(kern, kerne):
    """kern (satz_kern) gleich oder fast gleich einem aus kerne? Kurze Sätze („Ja, genau.“) nur bei genauer Gleichheit."""
    if kern in kerne: return True
    if len(kern.split()) < FAST_GLEICH_WOERTER: return False
    import difflib
    return any(len(k.split()) >= FAST_GLEICH_WOERTER and difflib.SequenceMatcher(None, kern, k).ratio() >= FAST_GLEICH for k in kerne)


def antwort_text(gesprochen, echo, intern):
    """Was als Antwort gilt: die gesprochenen Sätze. Kam vom Sprachmodell nichts Sprechbares, auf den Satz eines Menschen der Ersatzsatz,
    auf einen eigenen Anstoß nichts ("")."""
    if gesprochen: return " ".join(gesprochen)
    if echo: return wahl(S_ECHO_STATT)
    return "" if intern else wahl(S_LEER)


HINWEIS_GRUSS = (" Der Mensch grüßt dich gerade ({art}). Grüß in einem ganzen Satz zurück, passend zur Uhrzeit oben, und häng einen kurzen eigenen Satz oder "
                 "eine Frage an (morgens: wie er geschlafen hat oder was heute ansteht; abends: wie der Tag war). Antworte nicht mit nur einem Wort.")
_GRUSS_NAME = {"morgen": "Guten Morgen", "tag": "Guten Tag", "abend": "Guten Abend", "nacht": "Gute Nacht"}


def gruss(text):
    """Kurzer Gruß oder Abschied (höchstens GRUSS_WOERTER Wörter)? Dann antwortet Momo auch ohne Namen und ohne Blick."""
    return bool(text and len(re.findall(r"\w+", text)) <= GRUSS_WOERTER and (GRUSS.search(text) or MO_KURZ.search(text) or gruss_zeit(text)))


RUF_FOLGEN = int(os.environ.get("MOMO_RUF_FOLGEN", "3"))
RUF_OFFEN_S = float(os.environ.get("MOMO_RUF_OFFEN", "20"))
RUF_GILT_S = float(os.environ.get("MOMO_RUF_GILT", "90"))
# „Hallo?“, die Bitte um Englisch und
# eine Frage wurden beantwortet, der vierte Satz 5 s nach Momos Antwort („But it sounds great.“) wurde ignoriert. Grund: ohne Beleg, wer
# spricht („Momo“, Blick oder erkannte Stimme), antwortet er im offenen Gespräch nur einmal (Schutz gegen den Fernseher, 13.11.), und
# Toms Stimme glich den gespeicherten Abdrücken nur zu 0,26 bis 0,43 (Grenze 0,55). Neuer Beleg ohne Kamera: dieselbe Stimme wie die,
# die Momo eben angesprochen hat. Der Abdruck dieser Stimme liegt nur im Arbeitsspeicher (höchstens PARTNER_N Sätze, PARTNER_S lang,
# weg beim Einschlafen), wird nie gespeichert und im Gäste-Modus gar nicht gebildet. Grenze gesetzt (# MESSEN am Gerät: die Werte
# stehen im Protokoll).
PARTNER_GLEICH = float(os.environ.get("MOMO_PARTNER_GLEICH", "0.45"))
PARTNER_S = 180.0
PARTNER_N = 4


def stimme_gleich(partner, v, jetzt):
    """Klingt dieser Satz (Abdruck v) wie die Stimme, die Momo zuletzt angesprochen hat? partner: [(zeit, abdruck)].
    → (gleich, höchste Ähnlichkeit). Ohne Abdruck (Satz zu kurz, Gäste-Modus) oder ohne Partner: (False, 0.0)."""
    if v is None: return False, 0.0
    werte = [float(sum(x * y for x, y in zip(a, v))) for t_, a in (partner or []) if jetzt - t_ < PARTNER_S]
    wert = max(werte, default=0.0)
    return wert >= PARTNER_GLEICH, wert


def partner_merken(partner, v, jetzt, gleich):
    """Die Stimme des Gesprächspartners fortschreiben. gleich: der Satz passt zur bisherigen Stimme → dazu (höchstens PARTNER_N);
    sonst hat jemand anderes Momo angesprochen → ab jetzt zählt diese Stimme."""
    if v is None: return partner or []
    alt = [(t_, a) for t_, a in (partner or []) if jetzt - t_ < PARTNER_S] if gleich else []
    return (alt + [(jetzt, v)])[-PARTNER_N:]
MENSCH_DA_S = 120.0                        # s: so lange nach einem echten Gesicht im Bild zählen fremde Sätze nicht als „Fernseher läuft“
NUR_RUF = re.compile(r"\W*(hey |hallo |he |na )?momo\W*", re.I)


def folge_nach_ruf(offen, nur_ruf, seit_antwort, klar, text, seit_ruf=0.0):
    """Gilt dieser Satz ohne „Momo“ noch dem Roboter, weil ihn eben jemand mit Namen gerufen hat?
    offen: wie viele Folgesätze noch erlaubt sind; nur_ruf: der Ruf war nur sein Name („Momo?“), der eigentliche Satz kommt
    erst; seit_antwort: Sekunden seit Momos letztem Satz; seit_ruf: Sekunden seit dem Ruf bzw. dem letzten genutzten Folgesatz."""
    return bool(klar and offen > 0 and seit_antwort < RUF_OFFEN_S and seit_ruf < RUF_GILT_S and (nur_ruf or ANSPRACHE.search(text or "")))


def menschen_im_raum(momo):
    """Sind Menschen da, die miteinander reden (kein Fernseher)? Ja, wenn Momo eben erst mit einem Menschen gesprochen hat oder
    in den letzten zwei Minuten ein echtes Gesicht im Bild war und kein Bildschirm läuft. Der Kopf ist fest: wer nicht genau
    vor der Kamera steht, ist nur ab und zu kurz zu sehen."""
    if time.monotonic() - momo.letzte_mensch < 45: return True
    if SEHEN is None: return False
    if hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft(): return False
    g_ = SEHEN.SICHT.get("gesicht")
    zuletzt = time.time() if g_ else SEHEN.SICHT.get("weg_seit", 0)
    return bool(g_) or (SEHEN.SICHT.get("seit", 0) > 0 and time.time() - zuletzt < MENSCH_DA_S)


# Hörtest: Whisper bekam den Ton und machte Unsinn daraus; warum,
# ließ sich aus dem Protokoll nicht sagen. Auf „Hörtest“ (getippt oder gesprochen) spricht der Mensch einen festen Satz. Momo wertet die
# HOERTEST_S Sekunden danach für jeden Mikrofon-Kanal und für die Mischung aus: Pegel, Abstand zum Rauschen, Sprach-Erkennung, Whisper.
# Die Zahlen stehen im Protokoll; ist ein Kanal klar besser als die Mischung, stellt Momo ihn ein. Der Ton wird nicht gespeichert.
HOERTEST = re.compile(r"\b(hör-?test|hoer-?test|mikrofon-?test|mikro-?test)\b", re.I)
HOERTEST_SATZ = "Momo, wie spät ist es, und wie wird das Wetter morgen?"
HOERTEST_S = 7.0
S_HOERTEST = ["Hörtest. Sprich bitte gleich in normaler Lautstärke diesen Satz: " + HOERTEST_SATZ + " Jetzt."]
# Leiser Hörtest. Am Gerät war nicht zu klären, wo leise Sätze
# verloren gehen: Die Zeilen „Sprache nur schwach erkannt“ (350 seit 19.11.) liegen zur Hälfte nachts zwischen 2 und 5 Uhr (Geräusche),
# verworfene Sätze hatten keinen Pegel im Protokoll, und in der Simulation (FLEURS, Raumrauschen −46 dB) erkennt die Sprach-Erkennung
# Sätze bis −45 dB. „Momo, Hörtest leise“: derselbe Ablauf, der Mensch spricht leise; je Kanal steht zusätzlich im Protokoll, an welcher
# Stelle der Satz hängen bliebe (Satzbeginn, Sicherheit von Whisper ohne „Momo“, Grenze für „wohl weiter weg“).
HOERTEST_LEISE = re.compile(r"\bleise\w*", re.I)
S_HOERTEST_LEISE = ["Leiser Hörtest. Sprich gleich so leise, wie du sonst leise mit mir redest, diesen Satz: " + HOERTEST_SATZ + " Jetzt."]


def hoertest_messen(ton, kanal):
    """ton: beide Kanäle (S16_LE, abwechselnd), kanal: "0" | "1" | "mittel" → Messwerte dieses Kanals (ohne Whisper)."""
    import numpy as np
    x = np.frombuffer(hoer.ein_kanal(ton, kanal), np.int16).astype(np.float32) / 32768
    bl = x[:len(x) // 512 * 512].reshape(-1, 512)
    db = 20 * np.log10(np.sqrt((bl ** 2).mean(1)) + 1e-9)
    laut, leise = float(np.percentile(db, 90)), float(np.percentile(db, 10))
    p = []
    if VAD is not None and getattr(VAD, "_S", None) is not None:
        st = VAD.Strom(16000); p = [st.fenster(b.copy()) for b in bl]
    folge, beginnt = 0, False                                    # wie die Satz-Erkennung: 3 Blöcke in Folge über VAD_AN
    for q in p:
        folge = folge + 1 if q >= getattr(hoer, "VAD_AN", 0.3) else 0
        if folge >= 3: beginnt = True; break
    return {"kanal": kanal, "sprache_db": laut, "ruhe_db": leise, "abstand_db": laut - leise, "vad_max": max(p) if p else -1.0,
            "vad_03_s": sum(1 for q in p if q >= 0.3) * 512 / 16000, "vad_05_s": sum(1 for q in p if q >= 0.5) * 512 / 16000, "spitze": float(np.abs(x).max()),
            "beginnt": beginnt if p else None, "pegel": satz_pegel((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())}


def hoertest_haengt(w):
    """Wo bliebe ein Satz mit diesen Werten ohne „Momo“ hängen? → Text oder "" (käme durch)."""
    if w.get("beginnt") is False: return "die Satz-Erkennung hätte keinen Satz begonnen"
    if w.get("logprob", -9.0) < getattr(hoer, "MIN_LOGPROB", -0.7): return f"Whisper zu unsicher ({w.get('logprob', -9.0):.2f}, Grenze {getattr(hoer, 'MIN_LOGPROB', -0.7)})"
    if -100.0 < w.get("pegel", 0.0) < LEISE_DB: return f"zu leise ({w['pegel']:.0f} dB, Grenze {LEISE_DB:.0f}: gilt als Gespräch weiter weg)"
    return ""


def hoertest_woerter(text):
    """Wie viele Wörter des Test-Satzes stehen im verstandenen Text? → (gefunden, von)"""
    soll = re.findall(r"\w+", hoer.norm(HOERTEST_SATZ))
    ist = re.findall(r"\w+", hoer.norm(hoer.RUF.sub("Momo", text or "")))
    n = 0
    for w in soll:
        if w in ist: ist.remove(w); n += 1
    return n, len(soll)


def hoertest_fenster(pcm, fenster=(None, 768, 512)):
    """Denselben Ton mit vollem und mit kleinerem Whisper-Fenster hören: Rechenzeit und verstandene Wörter des Test-Satzes je Fenster.
    Whisper 1,4 s, bei jedem Satz gleich lang). Am Hören ändert sie nichts. Ein Fenster, das kürzer wäre als der Ton, entfällt."""
    dauer, aus = len(pcm) / 2 / hoer.RATE, []
    for ctx in fenster:
        if ctx is not None and ctx < dauer * 50 + 64: continue
        t = time.monotonic()
        try: tx = hoer._anfrage(pcm, "de", still=True, **({"audio_ctx": ctx} if ctx else {}))
        except Exception as e: aus.append({"fenster": ctx, "fehler": type(e).__name__}); continue
        n, von = hoertest_woerter(tx)
        aus.append({"fenster": ctx, "s": time.monotonic() - t, "woerter": n, "von": von})
    return aus


def hoertest_fenster_zeile(werte):
    return "  Hörtest Whisper-Fenster (Antwortzeit): " + " | ".join(
        ("voll" if w["fenster"] is None else f"Fenster {w['fenster']}") + (f": Fehler {w['fehler']}" if "fehler" in w else f"{'' if w['fenster'] is None else ':'} {w['s']:.2f} s, {w['woerter']} von {w['von']} Wörtern")
        for w in werte)


def hoertest_wahl(werte, jetzt):
    """Welcher Kanal soll gelten? Ein einzelner Kanal gewinnt nur, wenn er klar besser ist als die Mischung: mindestens zwei Wörter mehr
    verstanden, oder gleich viele (±1) und Whisper deutlich sicherer (+0,2). Sonst bleibt, was eingestellt ist."""
    m = next((w for w in werte if w["kanal"] == "mittel"), None)
    if m is None: return jetzt
    beste = max((w for w in werte if w["kanal"] != "mittel"), key=lambda w: (w["woerter"], w["logprob"]), default=None)
    if beste is None: return jetzt
    if beste["woerter"] >= m["woerter"] + 2 or (beste["woerter"] >= m["woerter"] - 1 and beste["woerter"] >= 3 and beste["logprob"] >= m["logprob"] + 0.2):
        return beste["kanal"]
    return jetzt


VOR_IHM = 0.10                             # Gesichtsbreite / Bildbreite, ab der jemand „vor ihm steht“ (rund 1 m und näher). MESSEN
NACHFRAGEN_MAX = 4                         # so viele Nachfragen in Folge ohne verstandene Antwort, dann Schmollen
NACHFRAGEN_FENSTER = 600                   # s: liegt die letzte Nachfrage länger zurück, beginnt die Zählung neu
S_SCHMOLL_STILL = ["Okay. Ich schmolle jetzt. Sag Momo, wenn du mich brauchst."]
# Display aus (
# oder ähnlich, wäre cool als Gimmick“). Momo fragt das Display alle DISPLAY_PING_S, ob es noch da ist (ping → pong, gibt es seit Firmware
# 3.5.0). Kommt DISPLAY_WEG_S lang nichts zurück, obwohl es vorher geantwortet hat, ist es aus (Strom, Kabel, abgestürzt). Dann sagt er es
# einmal mit einem Spruch, wenn jemand da ist; kommt es wieder, sagt er auch das. Dass das Licht nur dunkel gestellt ist, merkt er so nicht:
# das Display antwortet dann weiter.
DISPLAY_PING_S, DISPLAY_WEG_S, DISPLAY_SAGEN_S = 8.0, 25.0, 120.0      # MESSEN am Gerät
S_DISPLAY_AUS = ["Hey, wer hat das Licht ausgemacht? Ich seh nichts mehr! Ach nee: ihr seht mich nicht mehr. Mein Gesicht ist aus.",
                 "Huch, mein Gesicht ist weg. Ich seh nichts mehr! Na gut, ich schon. Aber ihr mich nicht.",
                 "Oh. Mein Display ist aus. Ohne Gesicht fühle ich mich ganz nackt. Kann mal jemand nachsehen?"]
S_DISPLAY_DA = ["Ah, Licht an. Da ist mein Gesicht wieder.", "So, da bin ich wieder. Habt ihr mich vermisst?"]


def display_takt(d, jetzt, jemand_da, darf_reden):
    """Ein Schritt der Display-Überwachung. d: {"ping_t", "pong_t" (None: hat noch nie geantwortet), "weg", "sagen", "gesagt_t"}.
    → Liste von Schritten: "ping" (anfragen), "weg" (eben ausgefallen), "da" (eben wieder da), "sag_aus" / "sag_da" (Spruch sagen)."""
    tun = []
    if jetzt - d["ping_t"] >= DISPLAY_PING_S: d["ping_t"] = jetzt; tun.append("ping")
    if d["pong_t"] is None: return tun                                       # kein Display angeschlossen oder nie geantwortet: nichts zu merken
    if not d["weg"] and jetzt - d["pong_t"] > DISPLAY_WEG_S:
        d["weg"], d["sagen"] = True, "aus"; tun.append("weg")
    elif d["weg"] and jetzt - d["pong_t"] <= DISPLAY_PING_S:
        d["weg"] = False; d["sagen"] = "da" if d["sagen"] is None else None      # „wieder da“ nur, wenn er den Ausfall auch angesagt hat
        tun.append("da")
    if d["sagen"] and jemand_da and darf_reden and (d["sagen"] == "da" or jetzt - d["gesagt_t"] > DISPLAY_SAGEN_S):
        tun.append("sag_" + d["sagen"]); d["gesagt_t"] = jetzt; d["sagen"] = None
    return tun


KOERPER_MELDEN = os.environ.get("MOMO_KOERPER_MELDEN", "1") != "0"
# Jetson Orin NX drosselt laut eigenem Wärmeplan ab 99 °C (cpu-thermal, passiv),
# Abschaltung 104,5 °C. Die Schwelle liegt 9 °C unter der Drosselung; 75 °C war im Kopf mit eingeschaltetem Lüfter normaler Betrieb.
SCHWITZ_AB, SCHWITZ_ENDE, SCHWITZ_SAGEN_S, SCHWITZ_TAKT_S = 90.0, 83.0, 600.0, 30.0      # °C heiß / wieder kühl, s zwischen Sprüchen, s zwischen Messungen. MESSEN im Kopf
# Auch der Raspberry Pi (Rückenmark) zählt (
# werden“). Der Pi drosselt ab 80 °C (Raspberry-Pi-Doku); die Schwelle liegt 10 °C darunter. MESSEN im Rücken
SCHWITZ_PI_AB, SCHWITZ_PI_ENDE = 70.0, 63.0
WAERME_GRENZEN = {"Jetson": (SCHWITZ_AB, SCHWITZ_ENDE), "Pi": (SCHWITZ_PI_AB, SCHWITZ_PI_ENDE)}
S_WARM_WER = {"Jetson": "Mein Jetson, also mein Gehirn, hat {g} Grad.", "Pi": "Mein Rückenmark, der Raspberry Pi, hat {g} Grad."}
S_SCHWITZT = ["Puh, mir wird ganz schön warm. Ich glaube, mein Kopf raucht gleich.", "Uff, ist das heiß hier drin. Ich schwitze schon Elektronen.",
              "Mir ist warm. Kann mir mal jemand Luft zufächeln?"]
DUNKEL_UNTER, HELL_UEBER, DUNKEL_FALL_S, DUNKEL_SAGEN_S, DUNKEL_FRIST_S = 12.0, 40.0, 3.0, 180.0, 20.0      # Helligkeit 0–255 des kleinen Graubilds. MESSEN am Gerät
S_DUNKEL = ["Hey, ich seh nichts mehr! Hält mir jemand die Augen zu?", "Huch, alles schwarz. Wer hat das Licht ausgemacht?", "Ich seh nichts mehr! Ist da was vor meiner Kamera?"]
S_HELL = ["Ah, ich kann wieder sehen.", "Da seid ihr ja wieder."]


UNTERBRECHEN_PROBE, UNTERBRECHEN_FEHL_MAX, UNTERBRECHEN_FOLGE_S = 20, 3, 8.0      # MESSEN am Gerät
UNTERBRECHEN_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "unterbrechen.json")
UNTERBRECHEN_SELBST = "MOMO_WECK_BEIM_SPRECHEN" not in os.environ
UNTERBRECHEN_AN = True                 # Einstellung „unterbrechen“; aus: Momo redet immer zu Ende
UNTERBRECHEN_WERT = 0.99


MENSCH_SATZ_MAX_S = 25.0                   # s: länger läuft kein Satz (MAX_SATZ 20 s plus Vorlauf)


def mensch_spricht_gerade(jetzt=None):
    """Hat eben ein Satz begonnen, der noch nicht zu Ende ist? Dann rechnet das Seh-Modell nicht (Zuschauen, Raum-Blick): es belegt den
    Grafikchip, und Whisper wartet."""
    jetzt = time.monotonic() if jetzt is None else jetzt
    s_, e_ = HOER.get("satz_start", -1e9), HOER.get("satz_ende", -1e9)
    return s_ > e_ and jetzt - s_ < MENSCH_SATZ_MAX_S


# ── Dazwischenreden (
# muss er auch das thema verstehen und darauf eingehen“). Erkennung in dazwischen.py (Tonhöhe und Pegel gegen Momos gespielten Ton),
# Selbst-Einstellung wie beim Unterbrechen mit „Momo“: erst messen (zählen, nicht abbrechen), nach 20 Antworten mit höchstens einem
# Treffer an; dreimal abgebrochen, ohne dass ein Satz folgte: zurück zum Messen. Einstellung „unterbrechen“ gilt für beides.
DAZWISCHEN_AN = os.environ.get("MOMO_DAZWISCHEN", "1") != "0"
DAZWISCHEN_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "dazwischen.json")
# Weiterreden nach einem Fehlalarm. Protokoll 05.12.: 4-mal
# „Momo“ dazwischengerufen (Wert 0,99–1,00), 3-mal folgte kein Satz eines Menschen – Momo blieb mitten in der Antwort still.
# Jetzt: Spricht nach dem Abbruch FORTSETZEN_S lang niemand, sagt er den unterbrochenen Satz und den Rest der Antwort.
FORTSETZEN_S, FORTSETZEN_MAX_S = 3.0, 15.0   # MESSEN: Wartezeit; älter als das wird nichts mehr fortgesetzt
DAZW_ECHT_S = 4.0                          # s nach Momos Redeende: bis dahin muss der Satz des Menschen da sein (Whisper braucht ~1–2 s)
DAZW_ERKENNER = "sprache2"                 # Fassung des Erkenners in dazwischen.py (Zählstände gelten nur für dieselbe)
DAZW_HINWEIS_S = 30.0                      # s: so lange nach dem Abbruch geht der Hinweis „du wurdest unterbrochen“ mit der Antwort


def dazwischen_gehoert(momo, grund=""):
    """Rückruf aus dem Lese-Faden: jemand redet, während Momo spricht. → "messen" | "an" | None."""
    if not momo.spricht.is_set() or not UNTERBRECHEN_AN: return None
    dz = momo.dazw
    momo.dazw_t = time.monotonic()                        # jemand hat in diese Antwort hineingeredet (gegen Schmollen, siehe leerlauf)
    if dz["modus"] == "messen":
        # Auch echte Einwürfe zählten in der Probe als
        # Fehlalarm, so konnte sie im echten Gespräch nie bestehen und Momo redete immer zu Ende. Jetzt entscheidet erst, ob danach ein
        # Satz eines Menschen kam (dazwischen_pruefen): dann war es ein echter Einwurf und zählt nicht gegen die Probe.
        dz.setdefault("mess_offen", []).append(time.monotonic())
        print(f"  Dazwischenreden (Messung): fremde Stimme, während Momo spricht ({grund}; wird geprüft, ob ein Mensch etwas sagte)", flush=True)
        E("info", "Dazwischenreden (Messung): Treffer"); return "messen"
    dz["offen_t"] = time.monotonic()
    st = getattr(momo, "stimme", None)
    gesagt = " ".join(getattr(st, "gespielt", []) or [])
    if st is not None: st.abbrechen()
    momo.unterbrochen_t = time.monotonic()
    for v in reversed(momo.verlauf):                       # im Verlauf steht nur, was wirklich zu hören war
        if v.get("role") == "assistant": v["content"] = (gesagt + " …") if gesagt else "…"; break
    momo.dazw_kontext = {"gesagt": gesagt, "t": time.monotonic()}
    momo.ruf_folge, momo.ruf_nur, momo.ruf_t = max(getattr(momo, "ruf_folge", 0), 1), True, time.monotonic()     # die Antwort braucht kein „Momo“
    if hasattr(hoer, "DAZW"): hoer.DAZW["offen_bis"], hoer.DAZW["vorlauf_jetzt"] = time.monotonic() + 20.0, True
    print(f"  Dazwischenreden: jemand spricht, während Momo redet ({grund}) – Momo hört auf und hört zu", flush=True)
    E("hoert", "Dazwischenreden: Momo hört auf und hört zu")
    try: momo.g.zeige("zuhoeren", immer=True)
    except Exception: pass
    return "an"


def dazwischen_pruefen(dz, jetzt, sprache_t, spricht, folge_s=None):
    """Messung: offene Treffer auswerten, sobald Momo folge_s lang still ist (rede_ende). Ton, den ein Mensch während Momos Rede
    sagt, kommt erst nach der Rede an. Hat danach ein Mensch gesprochen (sprache_t: nach Whisper, auch undeutlich, keine Geräusche),
    war es ein echter Einwurf: zählt nicht. Sonst zählt er als Treffer ohne Grund. → (echt, fehlalarm) dieses Schritts."""
    folge_s = UNTERBRECHEN_FOLGE_S if folge_s is None else folge_s
    echt = fehl = 0
    ende = dz.get("rede_ende", 0.0)
    if spricht or not ende or jetzt - ende < folge_s: return 0, 0
    for t_ in list(dz.get("mess_offen", [])):
        if t_ > ende: continue                              # gehört zur nächsten Rede
        dz["mess_offen"].remove(t_)
        # Jeder spätere Satz (auch 10 s danach, im lebhaften Gespräch fast immer) galt als echter Einwurf. So bestand
        # die Probe trotz Fehlalarmen, und Momo brach danach seinen Witz grundlos ab. Echt ist der Einwurf nur, wenn der Satz bald kam.
        if t_ < sprache_t <= ende + DAZW_ECHT_S: echt += 1
        else: fehl += 1; unterbrechen_takt(dz, "treffer")
    return echt, fehl


def eigene_worte_weg(text, gesagt):
    """Momos eigene letzte Worte vorn im gehörten Satz (sie lagen im Ton vor der Auslösung) streichen. Ist alles von ihm, bleibt nichts."""
    if not text or not gesagt: return text or ""
    norm = lambda w: re.sub(r"\W", "", w.lower())
    g_ = " " + " ".join(norm(w) for w in gesagt.split()[-25:]) + " "
    teile = list(re.finditer(r"\S+", text)); t_ = [norm(m.group(0)) for m in teile]
    # Nur eine zusammenhängende Wortfolge aus Momos letzten Worten zählt (ab zwei Wörtern; ein einzelnes nur, wenn es alles ist):
    # sonst fiele ein „Ich“ oder „Und“ am Anfang des Menschen weg, nur weil Momo es auch gesagt hat.
    for k in range(len(t_), 0, -1):
        if (k >= 2 or k == len(t_)) and " " + " ".join(t_[:k]) + " " in g_:
            return text[teile[k].start():].strip() if k < len(teile) else ""
    return text


def unterbrochen_hinweis(momo, jetzt=None):
    """Zusatz für die nächste Antwort nach einem Abbruch durch Dazwischenreden (einmal, binnen DAZW_HINWEIS_S)."""
    jetzt = time.monotonic() if jetzt is None else jetzt
    k = getattr(momo, "dazw_kontext", None)
    if not k or jetzt - k["t"] > DAZW_HINWEIS_S: return ""
    momo.dazw_kontext = None
    return (" (Du wurdest eben beim Sprechen unterbrochen." + (f" Gesagt hattest du bis dahin: „{k['gesagt']}“." if k["gesagt"] else "")
            + " Geh auf das ein, was jetzt gesagt wurde; deinen alten Gedanken führst du nur zu Ende, wenn er noch passt.)")


def eigener_name_gehoert(momo):
    """True, wenn Momo gerade selbst einen Satz mit „Momo“ spricht: ein Treffer der Namens-Erkennung ist dann seine eigene Stimme
   . Ohne Stimme (Konsole) False."""
    st = getattr(momo, "stimme", None)
    f = getattr(st, "eigener_name_jetzt", None) if st is not None else None
    try: return bool(f and f())
    except Exception as e:
        print("  Eigener Name:", repr(e)[:80]); return False


def unterbrechen_takt(d, ereignis):
    """Ein Schritt der Selbst-Einstellung. d: {"modus": "messen" | "an", "antworten", "treffer", "fehl", "probe"}.
    ereignis: "antwort" (Momo hat eine Antwort zu Ende gesprochen), "treffer" (Namens-Erkennung schlug an, während er sprach, im
    Modus messen), "fehl" (er hat abgebrochen, es folgte kein Satz), "echt" (er hat abgebrochen, ein Satz folgte).
    → "an" (eben eingeschaltet), "aus" (eben zurück zum Messen), "weiter" (Probe nicht bestanden, misst neu) oder None."""
    if ereignis == "treffer" and d["modus"] == "messen": d["treffer"] += 1
    elif ereignis == "antwort" and d["modus"] == "messen":
        d["antworten"] += 1
        if d["antworten"] >= UNTERBRECHEN_PROBE:
            d["probe"] = d["treffer"]; d["antworten"], d["treffer"] = 0, 0
            if d["probe"] <= 1: d["modus"], d["fehl"] = "an", 0; return "an"
            return "weiter"
    elif ereignis == "fehl" and d["modus"] == "an":
        d["fehl"] += 1
        if d["fehl"] >= UNTERBRECHEN_FEHL_MAX: d.update(modus="messen", antworten=0, treffer=0, fehl=0); return "aus"
    elif ereignis == "echt": d["fehl"] = 0
    return None


def unterbrechen_laden(datei=None):
    """Gemerkter Modus („an“ nach bestandener Probe), sonst „messen“. datei: auch für das Dazwischenreden (DAZWISCHEN_DATEI)."""
    try: j = json.load(open(datei or UNTERBRECHEN_DATEI, encoding="utf-8"))
    except Exception: j = {}
    m = j.get("modus")
    # Der Zählstand der Probe stand nur im Speicher. Nach jedem Neustart (Update, Strom) fing sie bei 0 an und kam nie bis 20.
    zahl = lambda k: int(j.get(k, 0)) if isinstance(j.get(k, 0), (int, float)) else 0
    d = {"modus": m if m in ("messen", "an") else "messen", "antworten": zahl("antworten"), "treffer": zahl("treffer"), "fehl": 0, "probe": 0,
         "offen_t": 0.0, "sprach": False, "mess_offen": []}
    # Das Dazwischenreden hört jetzt mit Sprach-Erkennung (dazwischen.VAD_PEGEL). Zählstände des alten Erkenners (Fehlalarme durch
    # Lüfter/Servos) gelten nicht für den neuen: frisch messen.
    if datei == DAZWISCHEN_DATEI:
        d["erkenner"] = DAZW_ERKENNER
        if j.get("erkenner") != DAZW_ERKENNER: d.update(modus="messen", antworten=0, treffer=0)
    return d


def unterbrechen_merken(d, datei=None):
    try:
        os.makedirs(os.path.dirname(datei or UNTERBRECHEN_DATEI), exist_ok=True)
        ziel = datei or UNTERBRECHEN_DATEI
        with open(ziel + ".neu", "w", encoding="utf-8") as f_:
            json.dump({"modus": d["modus"], "antworten": d.get("antworten", 0), "treffer": d.get("treffer", 0), "zeit": time.strftime("%d.%m.%Y %H:%M"),
                       **({"erkenner": d["erkenner"]} if d.get("erkenner") else {})}, f_)
        os.replace(ziel + ".neu", ziel)                   # Stromausfall: alte Datei bleibt ganz
    except Exception: pass


def waerme_takt(d, grad, jetzt, jemand_da, darf_reden, ab=None, ende=None):
    """Ein Schritt der Wärme-Überwachung. d: {"heiss", "gesagt_t"}; grad: wärmste Stelle des Rechners in °C oder None; ab/ende: Schwellen
    (ohne Angabe die des Jetson). → Schritte: "heiss" (eben heiß geworden: Gesicht), "kuehl" (wieder kühl), "sag" (Spruch, höchstens alle
    SCHWITZ_SAGEN_S)."""
    if grad is None: return []
    ab, ende = (SCHWITZ_AB if ab is None else ab), (SCHWITZ_ENDE if ende is None else ende)
    tun = []
    if not d["heiss"] and grad >= ab: d["heiss"] = True; tun.append("heiss")
    elif d["heiss"] and grad <= ende: d["heiss"] = False; tun.append("kuehl")
    if d["heiss"] and jemand_da and darf_reden and jetzt - d["gesagt_t"] > SCHWITZ_SAGEN_S: d["gesagt_t"] = jetzt; tun.append("sag")
    return tun


def dunkel_takt(d, hell, jetzt, jemand_da, darf_reden):
    """Ein Schritt: sieht Momo plötzlich nichts mehr? d: {"hell_t", "dunkel", "sagen", "seit", "gesagt_t"}; hell: mittlere Helligkeit des
    Kamerabilds (0–255) oder None. Plötzlich heißt: eben noch hell (höchstens DUNKEL_FALL_S her), jetzt fast schwarz – eine Hand vor der
    Kamera, Licht aus. Wird es langsam dunkel (Abend), sagt er nichts. → Schritte: "dunkel" (Gesicht), "hell" (wieder hell),
    "sag_dunkel" / "sag_hell" (Spruch; „wieder hell“ nur, wenn er das Dunkel auch angesagt hat)."""
    if hell is None: return []
    tun = []
    if hell >= HELL_UEBER:
        d["hell_t"] = jetzt
        if d["dunkel"]:
            d["dunkel"] = False; ploetzlich, d["seit"] = d["seit"] is not None, None
            if ploetzlich: tun.append("hell")
            d["sagen"] = "hell" if d["sagen"] is None and ploetzlich and d["angesagt"] else None
    elif hell < DUNKEL_UNTER and not d["dunkel"]:
        d["dunkel"], d["angesagt"] = True, False
        if jetzt - d["hell_t"] <= DUNKEL_FALL_S: d["seit"], d["sagen"] = jetzt, "dunkel"; tun.append("dunkel")
        else: d["seit"], d["sagen"] = None, None
    if d["sagen"] == "dunkel" and jetzt - (d["seit"] or jetzt) > DUNKEL_FRIST_S: d["sagen"] = None      # zu spät für den Spruch
    if d["sagen"] and jemand_da and darf_reden and (d["sagen"] == "hell" or jetzt - d["gesagt_t"] > DUNKEL_SAGEN_S):
        tun.append("sag_" + d["sagen"]); d["angesagt"] = d["sagen"] == "dunkel"
        if d["sagen"] == "dunkel": d["gesagt_t"] = jetzt
        d["sagen"] = None
    return tun


# ── Staubsaugroboter: Gegenstand richtigstellen, Geräusche lernen, anderer Roboter ──
# „Es wäre auch cool, wenn er unseren Staubsaugroboter sehen und darauf reagieren könnte. Hören wird er ihn sicher. Das Geräusch kann
# er sich auch speichern.“ – „Er weiß dann, er ist nicht der einzige Roboter.“ – „ein Kaffeemaschine neu gelernt, damit meint er
# unseren Staubsauger.“ Drei Teile: (1) „Das ist keine Kaffeemaschine, das ist unser Staubsaugroboter“ nimmt den falschen Eintrag
# zurück, sieht hin und merkt sich das Aussehen unter dem richtigen Namen; nennt der schnelle Erkenner das Ding falsch („Backofen“),
# heißt es ab dann so, wie der Mensch es genannt hat. (2) Gleichmäßige Geräusche lernt Momo mit Namen (geraeusche.py): Kennt er
# eins nicht und ist jemand da, fragt er einmal; später erkennt er es wieder. (3) Heißt das Ding nach einem Roboter, weiß Momo,
# dass er nicht der einzige Roboter im Haus ist, und grüßt den Kollegen.
GERAEUSCHE_AN = os.environ.get("MOMO_GERAEUSCHE", "1") != "0"
GERAEUSCH_TAKT_S, GERAEUSCH_FRAG_AB_S, GERAEUSCH_FRAG_PAUSE_S, GERAEUSCH_SAG_PAUSE_S, GERAEUSCH_GILT_S = 3.0, 20.0, 1800.0, 600.0, 20.0      # MESSEN am Gerät
ROBOTER_NAME = re.compile(r"robot|sauger|roomba|mähr", re.I)
_BEGLEITER = r"(?:unser\w*|mein\w*|dein\w*|eine[rnms]?|ein|der|die|das|den|dem)"
KEIN_DING = re.compile(r"\bdas ist (?:doch |aber |ja |gar )*kein(?:e|en)? (?P<alt>[\wäöüß-]+)\s*(?:[,.;!–-]\s*)?(?:sondern\s+)?(?:das ist\s+)?(?:doch |ja )*(?!das ist\b)(?P<neu>" + _BEGLEITER + r" [\wäöüß-]+)", re.I)
GERAEUSCH_MERKEN = re.compile(r"\b(?:merk\w*|lern\w*|speicher\w*) (?:dir )?(?:bitte |mal )*(?:das|dieses) geräusch\b(?:\W+(?:das ist|so klingt) (?P<n>" + _BEGLEITER + r" [\wäöüß-]+))?"
                              r"|\bso klingt (?P<n2>" + _BEGLEITER + r" (?-i:[A-ZÄÖÜ])[\wäöüß-]+)", re.I)
GERAEUSCH_FRAGE = re.compile(r"\bwas (?:hörst du|ist das für ein geräusch|für ein geräusch ist das|brummt da|summt da|rauscht da)\b", re.I)
GERAEUSCH_WEISS_NICHT = re.compile(r"\b(weiß (?:ich )?(?:auch )?nicht|keine ahnung|egal|vergiss es|lass gut sein|nichts)\b", re.I)
S_GERAEUSCH_FRAGE = ["Ich höre da ein Geräusch, das ich nicht kenne. Was ist das?", "Was brummt denn da? Das Geräusch kenne ich noch nicht.",
                     "Da läuft etwas, das ich noch nie gehört habe. Was ist das?", "Hörst du das auch? Was macht da so ein Geräusch?"]
S_GERAEUSCH_KEINS = ["Ich höre gerade kein gleichmäßiges Geräusch, das ich mir merken könnte."]
S_GERAEUSCH_WIE = ["Okay. Wie heißt das, was ich da höre?"]
S_GERAEUSCH_NOCHMAL = ["Und wie soll ich das Geräusch nennen? Sag einfach: Das ist …"]
S_ROBOTER_HOERT = ["Ah, das klingt nach {n}. Mein Kollege ist wieder unterwegs.", "Das klingt nach {n}. Hallo Kollege!"]
S_ROBOTER_SIEHT = ["Oh, da ist ja mein Kollege, {n}!", "Ich sehe meinen Kollegen, {n}. Fleißig, fleißig."]
S_GERAEUSCH_HOERT = ["Das klingt nach {n}."]
GERAEUSCH_KORREKTUR_S = 90.0                   # so lange nach „Das klingt nach …“ gilt „Nein, das sind Autos“ als Richtigstellung
GERAEUSCH_VERGISS = re.compile(r"\bvergiss\s+(?:bitte\s+)?(?:das|dieses|den|deinen)?\s*geräusch(?:\s+(?:von|vom|namens|mit dem namen)?\s*(?P<n>[^.!?]{1,40}?))?\s*[.!?]*$", re.I)
GERAEUSCH_UMBENENNEN = re.compile(r"\bdas geräusch(?:\s+(?P<alt>[\wäöüß-]+))? (?:heißt|nennt man|ist ein(?:e|en)?) (?P<n>[^.!?,]{2,40})"
                                  r"|\bbenenn\w* (?:das geräusch )?(?P<alt2>[\wäöüß-]+) (?:in|zu) (?P<n2>[^.!?,]{2,40}?) um\b", re.I)
_GERAEUSCH_NEIN_ANFANG = re.compile(r"^\W*(?:nein|nee|nö|quatsch|falsch|stimmt nicht|das ist kein|das sind keine|ist kein|sind keine)\b", re.I)
_GERAEUSCH_ORT = re.compile(r"\s+(?:draußen|da|hier|da draußen|auf der straße|vor dem haus|vorm haus|vorbei)\s*$", re.I)
S_GERAEUSCH_UMLERNEN = ["Soll ich mir das Geräusch als {n} merken? Ja oder Nein."]
S_GERAEUSCH_VERGESSEN_FRAGE = ["Soll ich das Geräusch {n} vergessen? Ja oder Nein."]
S_GERAEUSCH_VERGESSEN = ["Okay, das Geräusch {n} habe ich vergessen."]
S_GERAEUSCH_UNBEKANNT = ["Ein Geräusch mit dem Namen {n} kenne ich nicht."]
S_GERAEUSCH_WELCHES = ["Welches Geräusch soll ich vergessen? Sag zum Beispiel: Vergiss das Geräusch {n}."]
S_GERAEUSCH_LASSEN = ["Okay, dann bleibt es, wie es ist."]
S_GERAEUSCH_UMBENENNEN_FRAGE = ["Soll ich das Geräusch {alt} in {n} umbenennen? Ja oder Nein."]
S_GERAEUSCH_UMBENANNT = ["Okay, das Geräusch heißt jetzt {n}."]


def buchstaben_zusammen(text):
    """Buchstabiertes zusammenziehen: „B, A, C, K, Ofen“ → „Backofen“, „B A C K“ → „Back“ (, Tom buchstabierte,
    weil Whisper „Dachofen“ und „Packofen“ hörte). Nur Folgen von mindestens drei einzelnen Buchstaben."""
    def zus(m):
        w = re.sub(r"[^A-Za-zÄÖÜäöüß]", "", m.group(1)); rest = m.group(2) or ""
        if len(w) > 3 and w[0].lower() == w[1].lower(): w = w[1:]          # „mit B, B, A, C, K“: das erste B gehört zu „mit B“
        w = w[0].upper() + w[1:].lower()
        return w + rest.lower() if rest else w
    return re.sub(r"\b((?:[A-Za-zÄÖÜ][,.]?\s+){2,}[A-Za-zÄÖÜ])\b(?:[,.]?\s+([A-ZÄÖÜa-zäöüß][a-zäöüß]{2,}))?", zus, text or "")


def name_aehnlich(a, b):
    """Zwei Namen meinen dasselbe Ding, nur anders geschrieben oder verhört („Öfen“/„Ofen“/„Backofen“)? → bool"""
    def k(x): return ding_kurz(x).lower().replace("ö", "o").replace("ä", "a").replace("ü", "u")
    a, b = k(a), k(b)
    return bool(a and b) and (a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.7)


def geraeusch_korrektur(text, alt=None):
    """„Nein, das sind Autos.“ (kurz nach „Das klingt nach Öfen.“) → "Autos". „Nein, das ist kein Ofen, das sind die Autos draußen“ →
    "Autos". None: keine Richtigstellung (Satz beginnt nicht mit Nein/Quatsch/kein, oder kein greifbarer Name)."""
    try: import geraeusche
    except ImportError: return None
    t = re.sub(r"^\W*(?:(?:hey|hallo)\s+)?momo\W+", "", buchstaben_zusammen(text or ""), flags=re.I).strip()
    m_ = re.search(r"\bkein(?:e|en)?\s+[\wäöüß-]+\s*[.,;!]+\s*(?:sondern\s+|das (?:ist|sind)\s+)?(?P<n>(?:ein|eine|einen|der|die|das)\s+(?!(?:ist|sind|war|waren)\b)[\wäöüß-]+)", t, re.I)
    if m_ and not geraeusche.kein_name(ding_kurz(m_.group("n"))): return m_.group("n")       # „Kein Öfen. Ein Ofen.“
    # alt = was Momo eben genannt hat („Das klingt nach Öfen“). Nennt der Satz dieses Wort mit „kein“/„nicht“ und danach ein anderes
    # mit Begleiter, ist das die Richtigstellung, auch ohne Satzzeichen und ohne „Nein“ am Anfang.
    for k_ in (re.finditer(r"\b(?:kein(?:e|en)?|nicht)\s+(?P<x>[\wäöüß-]+)", t, re.I) if alt and "?" not in t else ()):
        if not name_aehnlich(k_.group("x"), alt): continue
        for y_ in re.finditer(r"\b(?P<n>(?:ein|eine|einen|der|die|das)\s+(?!(?:ist|sind|war|waren|heißt|geräusch|ding)\b)(?P<y>[\wäöüß-]+))", t[k_.end():], re.I):
            if y_.group("y").lower() != k_.group("x").lower() and not geraeusche.kein_name(ding_kurz(y_.group("n"))): return y_.group("n")
    if not _GERAEUSCH_NEIN_ANFANG.match(t) or "?" in t: return None
    for teil in reversed(re.split(r",|;|\bsondern\b|\bund\b", t)):
        teil = re.sub(r"^\W*(?:nein|nee|nö|quatsch|falsch|stimmt nicht)\b\W*", "", teil.strip(), flags=re.I).strip(" .!?")
        if not teil or re.search(r"\bkein", teil, re.I): continue
        teil = _GERAEUSCH_ORT.sub("", teil)
        if not re.match(r"(?:das|es)\s+(?:ist|sind|war|waren)\s", teil, re.I): continue
        n = geraeusch_name(re.sub(r"^es\s+", "das ", teil, flags=re.I))
        if n and not geraeusche.kein_name(n) and not DIALOG_NEIN.match(n): return n
    return None
_WEIBLICH = re.compile(r"(ung|heit|keit|schaft|ion|tät|maschine|lampe|tasche|flasche|tasse|kanne|pflanze|vase|kiste|dose|decke|schüssel|gabel|schere|brille|uhr|tür|"
                       r"tastatur|maus|couch|bank|kamera|zange|leiter|leine|kerze|schale|schachtel|tüte|mappe|karte|zeitung|fernbedienung)$", re.I)


def artikel_richtig(name):
    """„ein Kaffeemaschine“ → „eine Kaffeemaschine“. Nur für Endungen und Wörter, die sicher weiblich sind."""
    m = re.match(r"(ein)\s+([\wäöüß-]+)$", (name or "").strip(), re.I)
    return f"{m.group(1)}e {m.group(2)}" if m and _WEIBLICH.search(m.group(2)) else name


def ding_kurz(name):
    """„unser Staubsaugroboter“ → „Staubsaugroboter“ (ohne Begleiter, großer Anfang)."""
    n = re.sub(r"^" + _BEGLEITER + r"\s+", "", " ".join((name or "").split()).strip(" .,!?"), flags=re.I)
    return n[:1].upper() + n[1:] if n else ""


_KEIN_EIGENNAME = re.compile(r"^(?:das|der|die|den|dem|des|ein|eine|einen|nein|ja|momo|unser\w*|mein\w*|dein\w*|euer\w*|ich|du|er|es|sie|wir|ihr|mit|und|aber|okay|ok|also|"
                             r"ach|achso|hey|hallo|so|na|doch|nicht|kein\w*|hier|da|dort|jetzt|gerade|klar|genau|richtig|bitte|danke)$", re.I)
_GERAET = (r"[\wäöüß-]*(?:sauger|roboter|maschine|mäher|trockner|lüfter|ventilator|kühlschrank|föhn|fön|mixer|drucker|heizung|pumpe|bohrer|säge|"
           r"dunstabzug\w*|klimaanlage|luftreiniger|rasierer|zahnbürste|wasserkocher|kaffeemaschine)")
_EIGENNAME = r"(?-i:[A-ZÄÖÜ])[\wäöüß-]{2,29}"
GERAEUSCH_NAME_MUSTER = [
    re.compile(r"\bden namen\s+(?P<n>" + _EIGENNAME + r")(?:\s+als\s+(?P<art>(?:" + _BEGLEITER + r"\s+)?[\wäöüß-]+))?", re.I),
    re.compile(r"\b(?:heißt|heisst|hat den namen|namens|der name ist|sein name ist|ihr name ist|nennen wir|nennt sich)\s+(?P<n>" + _EIGENNAME + r")", re.I),
    re.compile(r"(?:^|[.!?]\s*)(?:" + _BEGLEITER + r"\s+)?(?P<n>" + _EIGENNAME + r")\s+ist\s+das\b", re.I),
    re.compile(r"^(?P<n>" + _EIGENNAME + r")\s*,\s*(?P<art>" + _BEGLEITER + r"\s+[\wäöüß-]+)", re.I),
]
GERAEUSCH_GERAET = re.compile(r"\b(?:" + _BEGLEITER + r"\s+|als\s+)(?P<art>" + _GERAET + r")\b", re.I)
GERAEUSCH_HOERST = re.compile(r"\b(?:merk\w*|lern\w*|speicher\w*)\b.*\b(?:hörst du|du (?:gerade |jetzt )?hörst|was du hörst)\b", re.I)


def _geraeusch_kein_name(n):
    import geraeusche
    return geraeusche.kein_name(n)


def geraeusch_antwort(text):
    """Name und Art aus einer Antwort auf „Was ist das?“ oder einer Bitte, das Geräusch zu merken. → (name, art) oder None.
    „Klinsmann, der Staubsauger. Klinsmann ist das.“ → ("Klinsmann", "der Staubsauger"); „Das ist unser Staubsaugroboter“ →
    ("unser Staubsaugroboter", None)."""
    t = re.sub(r"^\W*(?:(?:hey|hallo)\s+)?momo\W+", "", text or "", flags=re.I)
    t = re.sub(r"^\W*(?:nein|ja|ach so|achso|also|na ja|naja|genau|doch)\W+", "", t, flags=re.I).strip()
    name = art = None
    for m in GERAEUSCH_NAME_MUSTER:
        for x in m.finditer(t):
            if not _KEIN_EIGENNAME.match(x.group("n")) and not re.fullmatch(_GERAET, x.group("n"), re.I) and not _geraeusch_kein_name(x.group("n")):
                name, art = x.group("n"), (x.groupdict().get("art") or None); break
        if name: break
    if art is None:
        mg = GERAEUSCH_GERAET.search(t)
        if mg: art = mg.group("art")
    if name: return name, art
    n_ = geraeusch_name(t)
    import geraeusche
    return (n_, None) if n_ and not geraeusche.kein_name(n_) else None


def geraeusch_name(text):
    """Aus der Antwort auf „Was ist das?“ den Namen holen: „Das ist unser Staubsaugroboter.“ → „unser Staubsaugroboter“, „Das ist das
    Geräusch vom Staubsauger“ → „Staubsauger“. None: Der Satz ist keine Antwort darauf."""
    t = re.sub(r"^\W*(hey\s+|hallo\s+)?momo\W+", "", text or "", flags=re.I).strip().strip(" .!?")
    t2 = re.sub(r"^(?:das ist|das war|das sind|so klingt|das kommt)\s+", "", t, flags=re.I)
    t2 = re.sub(r"^(?:das geräusch\s+)?(?:von|vom)\s+", "", re.sub(r"^das geräusch\s+(?=von|vom)", "", t2, flags=re.I), flags=re.I)
    vorsatz = t2 != t
    m = re.match(r"(" + _BEGLEITER + r"\s+(?-i:[A-ZÄÖÜ])[\wäöüß-]+(?:\s+(?-i:[A-ZÄÖÜ])[\wäöüß-]+)?)\W*$", t2, re.I) or re.match(r"((?-i:[A-ZÄÖÜ])[\wäöüß-]{3,40})\W*$", t2) \
        or (re.match(r"(" + _BEGLEITER + r"\s+[\wäöüß-]{3,40})\W*$", t2, re.I) if vorsatz else None)
    return m.group(1).strip() if m else None


def geraeusch_takt(d, name, dauer, jetzt, jemand_da, darf_reden):
    """Ein Schritt. d: {"name", "name_t", "gesagt": {Name: Zeit}, "gefragt_t"}; name: wiedererkanntes Geräusch oder None; dauer: so lange
    läuft schon ein gleichmäßiges Geräusch (0 = keins). → Schritte: ("erkannt", Name) – eben (wieder) erkannt; ("sag", Name) – dazu
    etwas sagen, höchstens alle GERAEUSCH_SAG_PAUSE_S; ("frag",) – unbekannt und lang genug: einmal fragen, höchstens alle
    GERAEUSCH_FRAG_PAUSE_S."""
    tun = []
    if name:
        if d["name"] != name or jetzt - d["name_t"] > GERAEUSCH_GILT_S: tun.append(("erkannt", name))
        d["name"], d["name_t"] = name, jetzt
        if jemand_da and darf_reden and jetzt - d["gesagt"].get(name, -1e9) > GERAEUSCH_SAG_PAUSE_S: d["gesagt"][name] = jetzt; tun.append(("sag", name))
    elif dauer >= GERAEUSCH_FRAG_AB_S and jemand_da and darf_reden and jetzt - d["gefragt_t"] > GERAEUSCH_FRAG_PAUSE_S:
        d["gefragt_t"] = jetzt; tun.append(("frag",))
    return tun


GERAEUSCH_SPRACHE_S = 15.0                    # s: so lange nach einem Satz oder einem Gesicht gilt ein „bekanntes Geräusch“ als mögliche leise Sprache


def geraeusch_wohl_sprache(momo, jetzt):
    """57: Tom sprach weiter weg, die Sprach-Erkennung hielt es für Geräusch, und Momo sagte „Das klingt nach Beine.“
    (gelernte „Geräusche“ wie Beine, Tour, Kicken sind selbst Wortfetzen). Ist gerade ein Gesicht im Bild oder hat eben jemand gesprochen,
    sagt er zu einem wiedererkannten Geräusch nichts."""
    g_ = SEHEN.SICHT.get("gesicht") if SEHEN else None
    gesicht = bool(g_) and time.time() - g_.get("t", 0) < GERAEUSCH_SPRACHE_S
    return gesicht or jetzt - HOER.get("sprache_t", -1e9) < GERAEUSCH_SPRACHE_S or jetzt - getattr(momo, "letzte_mensch", -1e9) < GERAEUSCH_SPRACHE_S


def nachfrage(momo, satz, auftakt, mensch):
    """Eine Nachfrage („Ja? Ich hab dich nicht ganz verstanden.“, „Wie bitte?“, „Meinst du mich?“) sagen und zählen. Nach
    NACHFRAGEN_MAX Nachfragen in Folge ohne verstandene Antwort sagt Momo einmal, dass er schmollt, und bleibt dann still.
    → "gefragt" | "schmollt" (eben verkündet) | "still" (schmollt schon)."""
    jetzt = time.monotonic()
    if getattr(momo, "schmollt", False): return "still"
    if jetzt - getattr(momo, "nachfragen_t", -1e9) > NACHFRAGEN_FENSTER: momo.nachfragen_n = 0
    momo.nachfragen_n, momo.nachfragen_t = getattr(momo, "nachfragen_n", 0) + 1, jetzt
    if momo.nachfragen_n > NACHFRAGEN_MAX:
        momo.frage_zuletzt, momo.nachfrage_offen = False, False
        print(f"  Zustand: schmollt ({NACHFRAGEN_MAX}-mal nachgefragt, keine Antwort): redet erst wieder, wenn ihn jemand klar mit „Momo“ anspricht", flush=True)
        E("zustand", "schmollt: redet erst wieder, wenn ihn jemand mit „Momo“ anspricht")
        momo.sprechen(S_SCHMOLL_STILL[0], auftakt="schmollen", mensch=mensch, merken=False)
        momo.schmollt = True                               # erst nach dem Satz: ab jetzt sagt er von sich aus nichts mehr
        momo.gesicht_grund = ("schmollen", f"du {NACHFRAGEN_MAX}-mal nachgefragt hast und dir niemand verständlich geantwortet hat", time.monotonic())
        return "schmollt"
    if satz in S_NOCHMAL or satz in S_JA:                  # wiederholtes Nichtverstehen: sagen, was hilft
        if momo.nachfragen_n == 2: satz = wahl(S_NOCHMAL_NAEHER)
        elif momo.nachfragen_n >= 3: satz = wahl(S_NOCHMAL_TIPPEN)
    momo.sprechen(satz, auftakt=auftakt, mensch=mensch)
    return "gefragt"


def schmollt_noch(jetzt, geschmollt, letzte_mensch):
    """Zeigt Momo noch, dass er eben geschmollt hat? Ja, SCHMOLL_ZEIGEN_S lang, solange ihn seitdem niemand angesprochen hat."""
    return jetzt - geschmollt < SCHMOLL_ZEIGEN_S and letzte_mensch < geschmollt


def schmollen_vorbei(momo, im_text, klar):
    """Schmollt Momo, endet das nur mit einem klar verstandenen Satz, in dem „Momo“ steht. → True: Momo darf antworten."""
    if not getattr(momo, "schmollt", False): return True
    if not (im_text and klar): return False
    momo.schmollt, momo.nachfragen_n = False, 0
    momo.szene = (f"Du hast eben geschmollt, weil du {NACHFRAGEN_MAX}-mal nachgefragt hast und niemand geantwortet hat. Jetzt hat dich jemand mit deinem Namen angesprochen, es ist wieder gut.", time.monotonic())
    print("  Zustand: Schmollen vorbei (klar mit „Momo“ angesprochen)", flush=True); E("zustand", "hört zu")
    return True


FOLGE_OHNE_BELEG = 1                       # so viele Antworten hintereinander ohne „Momo“, bekannte Stimme oder Blick
ANT_BEIM_HOEREN = os.environ.get("MOMO_ANT_BEIM_HOEREN", "0") == "1"
WECK_EIGEN_S = 0.8                         # s nach der letzten Antennenbewegung zählt ein Treffer der Namens-Erkennung nicht. MESSEN
RUF_SPRACHE_S = 0.1                        # s: so viel Sprache muss ein kurzer Ruf („Momo!“) laut Sprach-Erkennung enthalten. MESSEN
TON_RUF_WOERTER = 6                        # bis zu so vielen Wörtern zählt der Name im Ton ohne weiteren Beleg


TON_RUF_ANFANG = 2.0                       # s: so früh im Satz muss der Name im Ton liegen, damit er auch im langen Satz zählt
TON_NAH_DB, TON_NAH_WERT = -15.0, 0.95     # Mensch direkt bei Momo (Satz lauter als −15 dB) und Name sicher im Ton → zählt (MESSEN)
TON_TV_NAH_S = 20.0                        # im Fernseh-Modus zählt der Name im Ton (ab TON_NAH_WERT), wenn so kurz vorher ein echtes Gesicht nah war


S_RUF_KURZ = ["Ja?", "Hm?", "Ja, was gibt's?"]
RUF_BITTE = re.compile(r"\b(du|dich|dir|dein\w*|kannst|könntest|würdest|bitte|mach|sag|zeig|spiel|erzähl|hilf|such|schau)\b", re.I)


def ruf_unter_menschen(text):
    """Name nur im Ton, während Menschen miteinander reden, niemand schaut her (Entscheidung „Frage/Bitte:
    antworten, sonst kurz ‚Ja?‘“; 18:05: „ich will ihn schon ansprechen, auch wenn er mich nicht sieht“). → "antworten" | "ja"."""
    return "antworten" if "?" in (text or "") or RUF_BITTE.search(text or "") or klarer_befehl(text) else "ja"


def ton_gilt(ton_ruf, woerter, bekannte_stimme, schaut, am_anfang=False, kulisse=False, bekannt_nah=False, telefon=False, nah=False, ton_wert=0.0, medien=False,
             war_nah=False, andere=False):
    """Zählt der im Ton erkannte Name als Ruf? Kurzer Satz: ja. Langer Satz nur, wenn der Name am Satzanfang lag (so spricht
    man ihn an: „Momo, such mal …“), bei bekannter Stimme oder mit Blick.
    Läuft im Hintergrund Sprache (Fernseher, Video, Gespräch anderer: `kulisse`), zählt der Ton-Treffer nur noch mit bekannter
    lagen zufällig am Anfang eines Tonabschnitts; jeder öffnete ein Gespräch (78 Antworten, 53 feste Sätze in den Film).
    bis 1,00), seine Stimme wurde nicht erkannt und er sah nicht her: alle vier zählten nicht. Ein bekannter Mensch nah vor ihm zählt
    jetzt wie ein Blick. Im Telefon-Modus zählt der Ton-Treffer nie (telefon): dort muss Whisper den Namen hören.
    (Profile vermischt), Gesicht nicht im Bild: zählte nicht. Jetzt zählt ein Treffer ab TON_NAH_WERT, wenn der Satz lauter als TON_NAH_DB
    war und weder Fernseh- noch Telefon-Modus läuft (medien, telefon)."""
    if telefon: return False
    if andere and not medien: return bool(ton_ruf and (schaut or bekannt_nah))
    if ton_ruf and nah and ton_wert >= TON_NAH_WERT and not medien: return True
    if ton_ruf and medien and war_nah and ton_wert >= TON_NAH_WERT: return True
    return bool(ton_ruf and (bekannte_stimme or schaut or bekannt_nah or (not kulisse and (woerter <= TON_RUF_WOERTER or am_anfang))))


BEFEHL_LOGPROB = -1.1                      # bis hierher gilt ein unsicher gehörter Satz, wenn er ein klarer Befehl ist (MESSEN)


WITZE = [
    ("Was ist grün und steht vor der Tür?", "Ein Klopfsalat."),
    ("Was ist braun und sitzt hinter Gittern?", "Eine Knastanie."),
    ("Was ist orange und wandert über die Berge?", "Eine Wanderine."),
    ("Was ist weiß und rollt den Berg hinauf?", "Eine Lawine mit Heimweh."),
    ("Was liegt am Strand und spricht undeutlich?", "Eine Nuschel."),
    ("Was ist schwarz-weiß und hüpft von Eisscholle zu Eisscholle?", "Ein Springuin."),
    ("Was ist ein Keks unter einem Baum?", "Ein schattiges Plätzchen."),
    ("Was essen Autos am liebsten?", "Parkplätzchen."),
    ("Wie nennt man einen Bumerang, der nicht zurückkommt?", "Stock."),
    ("Was macht ein Pirat am Computer?", "Er drückt die Enter-Taste."),
    ("Was ist das Lieblingsgemüse von Piraten?", "Die Arrr-tischocke."),
    ("Warum summen Bienen?", "Weil sie den Text nicht kennen."),
    ("Was machen zwei wütende Schafe?", "Sie kriegen sich in die Wolle."),
    ("Wohin gehen Kühe am liebsten?", "Ins Muh-seum."),
    ("Was macht eine Wolke, wenn es sie juckt?", "Sie fliegt zum Wolkenkratzer."),
    ("Was sitzt auf dem Baum und ruft Aha?", "Ein Uhu mit Sprachfehler."),
    ("Wie nennt man einen Cowboy ohne Pferd?", "Sattelschlepper."),
    ("Was sagt eine Schnecke, die auf einer Schildkröte reitet?", "Hui!"),
    ("Was ist bunt und läuft über den Tisch davon?", "Ein Fluchtsalat."),
    ("Was ist klein, grün und dreieckig?", "Ein kleines grünes Dreieck."),
    ("Welche Brille trägt man nie auf der Nase?", "Die Klobrille."),
    ("Was ist gelb und kann nicht schwimmen?", "Ein Bagger. Der hat nämlich nur einen Arm."),
    ("Treffen sich zwei Magnete. Sagt der eine:", "Was soll ich heute bloß anziehen?"),
    ("Warum können Geister so schlecht lügen?", "Weil man durch sie hindurchsehen kann."),
    ("Was sagt der große Stift zum kleinen Stift?", "Wachs mal, Stift!"),
    ("Wie heißt ein Spanier ohne Auto?", "Carlos."),
    ("Was ist ein Cowboy ohne Hut?", "Unbehütet."),
    ("Was machen Pilze auf einer Pizza?", "Sie funghieren als Belag."),
    ("Was macht ein Clown im Büro?", "Faxen."),
    ("Was ist rot und schlecht für die Zähne?", "Ein Ziegelstein."),
    ("Fritzchen fragt den Lehrer: Kann man für etwas bestraft werden, das man nicht gemacht hat? Der Lehrer sagt: Natürlich nicht.",
     "Sagt Fritzchen: Gut. Ich habe meine Hausaufgaben nicht gemacht."),
    ("Die Lehrerin fragt: Fritzchen, was ist die Hälfte von acht? Fritzchen fragt zurück: Waagerecht oder senkrecht?",
     "Waagerecht null, senkrecht drei."),
    ("Was isst ein Roboter am liebsten?", "Chips."),
    ("Was macht ein Roboter im Urlaub?", "Er lädt mal so richtig auf."),
    ("Wie nennt man ein Kaninchen im Fitnessstudio?", "Pumpernickel."),
    ("Mein WLAN und ich haben etwas gemeinsam.", "Wir sind beide manchmal nicht ganz verbunden."),
    # dazu
    ("Was liegt auf dem Boden und zittert?", "Ein Wackelpudding, der hingefallen ist."),
    ("Was sagt ein Nullbock zum anderen?", "Nix."),
    ("Warum hat der Roboter keine Angst im Dunkeln?", "Er hat immer ein paar LEDs dabei."),
    ("Was ist ein Roboter ohne Akku?", "Ein Möbelstück."),
    ("Warum war der Roboter so ruhig?", "Er war gerade im Energiesparmodus."),
    ("Wie nennt man einen Roboter, der immer im Kreis fährt?", "Einen Rundum-Bot."),
    ("Was sagt die Null zur Acht?", "Schicker Gürtel!"),
    ("Warum gehen Ameisen nicht in die Kirche?", "Weil sie In-Sekten sind."),
    ("Was ist das Lieblingsessen von Mathematikern?", "Pi-zza."),
    ("Was ist weiß und stört beim Essen?", "Eine Lawine."),
    ("Welcher Fisch kann am besten rechnen?", "Der Zählfisch."),
    ("Was macht ein Mathelehrer im Garten?", "Wurzeln ziehen."),
    ("Was sitzt im Dschungel und schummelt?", "Mogli."),
    ("Was ist gelb und hüpft durch den Wald?", "Ein Gummibär mit Sonnenbrand."),
    ("Wie nennt man einen Hasen im Weltall?", "Ein Sternschnuppe-Häschen."),
    ("Was macht ein Hund ohne Beine?", "Egal, er kommt sowieso nicht, wenn man ruft."),
    ("Warum fliegen Vögel im Winter in den Süden?", "Weil es zu Fuß zu weit ist."),
    ("Was ist ein Keks, der nie Zeit hat?", "Ein Hektik-Keks."),
    ("Warum trinken Mäuse keinen Alkohol?", "Weil sie Angst vor dem Kater haben."),
    ("Was steht auf dem Grabstein eines Mathematikers?", "Damit hat er nicht gerechnet."),
    ("Was ist ein Schaf ohne Beine?", "Eine Wolke."),
    ("Was macht ein Bäcker, wenn er gute Laune hat?", "Er ist total aus dem Häuschen. Und aus dem Brötchen."),
    ("Wie nennt man ein ängstliches Brot?", "Ein Schisserbrot."),
    ("Was ist schwarz-weiß und sitzt auf der Wäscheleine?", "Ein Zebra nach dem Waschen."),
    ("Warum können Elefanten nicht Fahrrad fahren?", "Weil sie keinen Daumen zum Klingeln haben."),
    ("Was sagt der Ozean zum Strand?", "Nichts. Er winkt nur."),
    ("Was ist braun und schwimmt unter Wasser?", "Ein U-Brot."),
    ("Was ist rot und sitzt auf dem Klo?", "Eine Tomate mit Bauchweh."),
    ("Was machen Roboter auf einer Party?", "Sie lassen die Platine kreisen."),
    ("Warum hat der Computer Schnupfen?", "Er hat ein Fenster offen gelassen."),
]
WITZE_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "witze_erzaehlt.json")

_WITZ_NICHT_GEHOERT = re.compile(r"\b(nichts|nix|nicht)\b[^.?!]{0,20}\b(gehört|gehoert|verstanden|mitbekommen)|\bwie bitte\b|\bnochmal den\b|"
                                 r"\bden (witz )?(nochmal|noch mal)\b|\bwiederhol", re.I)
S_WITZ_NOCHMAL = ["Okay, nochmal.", "Na gut, noch einmal.", "Dann nochmal von vorn."]


def witze_laden(datei=None):
    """Nummern der schon erzählten Witze (über Neustarts). Nur gültige Nummern."""
    try:
        j = json.load(open(datei or WITZE_DATEI, encoding="utf-8"))
        return [int(i) for i in j.get("erzaehlt", []) if isinstance(i, int) and 0 <= i < len(WITZE)]
    except Exception: return []


def witze_merken(erzaehlt, datei=None):
    ziel = datei or WITZE_DATEI
    try:
        os.makedirs(os.path.dirname(ziel), exist_ok=True)
        with open(ziel + ".neu", "w", encoding="utf-8") as f_: json.dump({"erzaehlt": list(erzaehlt)}, f_)
        os.replace(ziel + ".neu", ziel)
    except Exception as e: print("  Witze merken:", repr(e)[:80])


def witz_nicht_gehoert(text):
    """„Ich hab nichts gehört“, „Wie bitte?“, „Nochmal den Witz“ – gilt nur kurz nach einem Witz."""
    return bool(_WITZ_NICHT_GEHOERT.search(text or ""))


S_WITZ_VOR = ["Okay, pass auf.", "Einen hab ich.", "Na gut, hör zu.", "Der hier ist gut.", "Achtung, Witz."]
WITZ_NOCH_S = 90.0
_WITZ_WORT = re.compile(r"\b(flach)?witz(e|en|es|chen)?\b|\bscherz(e)?\b|\bjokes?\b|\b(witzel|bitz|vitz|wetz|wits)\b", re.I)
_WITZ_BITTE = re.compile(r"\b(erzähl\w*|erzaehl\w*|sag\w*|mach\w*|kennst|kannst|hast du|weißt du|noch|ander\w*|nächst\w*|bitte|leg\w*|hau\w*|bring\w*|tell|another|los)\b", re.I)
_WITZ_KEINE_BITTE = re.compile(r"\b(ist|war|sind|waren|wäre)\b[^.?!]{0,25}\bk?ein\w* (flach)?witz|\bwitz\w* (ist|war|sind|waren)\b", re.I)
_WITZ_NOCH = re.compile(r"^\W*(und )?(noch (mal )?(einen?|n|einer)|nochmal|einen anderen|noch so einen?|einen noch|weiter|mehr davon|another one)\W*(bitte)?\W*$", re.I)


def witz_bitte(text, eben_witz=False):
    """Bittet der Satz um einen Witz? Auch verhört („Ich zie mal Witzel.“, „noch einen anderen Bitz“). Ein Satz über Witze („Eigentlich
    ist das ein Witz.“, „Manche Witze sind seltsam.“) ist keine Bitte. eben_witz: Momo hat eben einen erzählt, dann reicht „Noch einen!“."""
    t = re.sub(r"^\W*(hey |hallo )?momo\W+", "", (text or "").strip(), flags=re.I)
    if eben_witz and _WITZ_NOCH.match(t): return True
    if not _WITZ_WORT.search(t) or _WITZ_KEINE_BITTE.search(t): return False
    teile = [x for x in re.split(r"[.?!]+", t) if _WITZ_WORT.search(x)]         # nur der Satzteil mit dem Wort zählt
    return any(_WITZ_BITTE.search(x) or len(re.findall(r"\w+", x)) <= 4 for x in teile)


def witz_waehlen(erzaehlt, zufall=None):
    """Nächster Witz: einer, der noch nicht dran war; sind alle erzählt, beginnt es von vorn. erzaehlt: Liste der Nummern (wird fortgeschrieben).
    → (frage, pointe)"""
    import random
    frei = [i for i in range(len(WITZE)) if i not in erzaehlt]
    if not frei: del erzaehlt[:-1]; frei = [i for i in range(len(WITZE)) if i not in erzaehlt]
    i = (zufall or random.choice)(frei); erzaehlt.append(i)
    return WITZE[i]


_Z_DING = r"(?P<ding>(?i:dein\w*|mein\w*|ein\w*|der|die|das|den)(?:\s+[a-zäöüß][\wäöüß-]*){0,2}\s+[A-ZÄÖÜ][\wäöüÄÖÜß-]+)"
_Z_DEIN = r"(?P<ding>(?i:dein\w*)(?:\s+[a-zäöüß][\wäöüß-]*){0,2}\s+[A-ZÄÖÜ][\wäöüÄÖÜß-]+)"
_Z_FUELL = r"(?:(?:mal|jetzt|hier|kurz|heute|schon|eben|gerade|dann|später|bald|übrigens|also)\s+)"
ZEIG_MUSTER = [
    # „Ich zeig dir mal deine Beine.“, „Ich hab dir deine Beine mitgebracht.“
    ("zeig", re.compile(r"(?i:\bich\s+(?:zeige?|bringe?|hab\w*|halte?)\s+dir\s+)(?i:" + _Z_FUELL + r"*)" + _Z_DING)),
    # so versteht Whisper den Satz manchmal: „Ich guck mal deine Beine.“ (nur mit „dein…“, sonst ist es ein anderer Satz)
    ("zeig", re.compile(r"(?i:\bich\s+(?:guck\w*|kuck\w*|schau\w*|zeige?)\s+)(?i:" + _Z_FUELL + r"+)" + _Z_DEIN)),
    # „Schau mal, deine Beine.“, „Guck mal hier: das sind deine Beine.“
    ("schau", re.compile(r"(?i:(?<!ich )(?<!wir )\b(?:schau|guck|kuck|sieh)\s+(?:mal|dir|her)(?:\s+(?:hier|her|an))?\s*[,:!.]?\s*(?:(?:das|hier)\s+(?:hier\s+)?(?:sind|ist)\s+)?)" + _Z_DING)),
    # „Das sind deine Beine.“, „Das hier ist ein Servo.“, „Hier sind deine Arme.“, „Das wird dein Kopf.“
    ("nenn", re.compile(r"(?i:\b(?:das|dies|hier)\s+(?:hier\s+|da\s+)?(?:sind|ist|wird|werden)\s+)(?i:" + _Z_FUELL + r"*)" + _Z_DING)),
]
# ohne Namen: „Ich will dir was zeigen.“, „Schau mal her.“ – er sieht hin und sagt, was er sieht (Weg über SCHAU), merkt sich aber nichts
ZEIG_OHNE = re.compile(r"\bich (?:will|möchte|muss|kann|wollte) dir (?:mal |kurz |jetzt |noch )*(?:et)?was zeigen\b|\bich zeige? dir (?:mal |kurz |jetzt )*(?:et)?was\b"
                       r"|\b(?:schau|guck|kuck|sieh) (?:mal|dir das)(?: bitte)?(?: her| hier| an)?\W*$|\bzeig ich dir\b", re.I)
# Menschen sind kein Gegenstand (dafür gibt es das Kennenlernen), und „Das ist deine Entscheidung“ zeigt nichts
_Z_MENSCH = re.compile(r"^(frau|mann|sohn|tochter|freund\w*|kolleg\w*|mutter|vater|mama|papa|bruder|schwester|kind\w*|chef\w*|oma|opa|nachbar\w*|baby|bekannte\w*|partner\w*"
                       r"|gast|gäste|besuch|besitzer\w*|erbauer\w*|familie|eltern|enkel\w*|junge|mädchen|mensch\w*|leute)$", re.I)
_Z_KEIN_DING = re.compile(r"^(schuld|sache|entscheidung|aufgabe|meinung|chance|problem|idee|frage|antwort|ernst|glück|pech|job|arbeit|zukunft|name|geburtstag|zuhause|wahl|recht"
                          r"|zeit|leben|tag|platz|stimme|witz|lied|musik|lieblings\w*|fehler|schuld|ding|moment|grund|ziel|plan|wunsch|traum|gefühl|antrieb|wort|satz|sprache|art"
                          r"|bisschen|paar|menge|art|beispiel|unterschied|geheimnis|ende|anfang|punkt|thema|wahrheit|quatsch|unsinn|spaß|scherz|witz|test|spiel)$", re.I)
ZEIG_MENSCH_S = 60.0                # so lange nach einem nahen Gesicht gilt ein Zeige-Satz als Ansprache (das Gezeigte verdeckt das Gesicht). MESSEN
ZEIG_FOLGE_S = 90.0                 # so lange nach einem Zeigen oder einer Seh-Frage lernt er auch aus „Das ist ein Servo.“
ZEIG_NOCHMAL_S = 2.5                # s bis zum zweiten Blick, wenn beim ersten noch nichts zu sehen war
ZEIG_MARKE = "So sieht es aus:"     # daran erkennt er im Wiki, was man ihm gezeigt hat
ZEIG_SCHEMA = {"type": "object", "required": ["zu_sehen", "beschreibung"], "properties": {"zu_sehen": {"type": "boolean"}, "beschreibung": {"type": "string"}}}
ZEIG_FRAGE = ("Du bist die Augen des Roboters Momo. Ein Mensch zeigt Momo gerade etwas und nennt es „{ding}“. Schau das Bild genau an. "
              "zu_sehen = true nur, wenn im Bild groß und deutlich ein Gegenstand zu sehen ist, den jemand hält oder hinhält und der zu diesem Namen passen kann. "
              "Ist nur der Raum oder nur ein Mensch zu sehen: false. beschreibung = ein bis zwei kurze deutsche Sätze, wie der Gegenstand aussieht "
              "(Farbe, Form, Material, auffällige Teile), so genau, dass Momo ihn wiedererkennt. Fang mit dem Aussehen an, nicht mit „Das Bild zeigt“. "
              "Beschreibe keine Menschen und rate nichts dazu. Bei false bleibt beschreibung leer.")
S_ZEIG_SEHE_NICHT = ["{d}? Ich erkenne noch nichts. Halt das bitte ruhig vor meine Kamera.", "{d}? Das sehe ich noch nicht richtig. Zeig mir das bitte näher an der Kamera."]


def zeig_satz(text):
    """Zeigt mir jemand etwas und nennt es? → (art, ding): art „zeig“ („Ich zeig dir deine Beine“, „Schau mal, ein Servo“) oder
    „nenn“ („Das sind deine Beine“); ding wie gesagt („deine Beine“). Sonst ("", None). Menschen und Abstraktes zählen nicht."""
    t = " ".join((text or "").split())
    for art, muster in ZEIG_MUSTER:
        m = muster.search(t)
        if not m: continue
        ding = m.group("ding").strip()
        nomen = ding.split()[-1]
        if _Z_MENSCH.match(nomen) or _Z_KEIN_DING.match(nomen): continue
        # „Schau mal, deine Beine“ ist Zeigen; „Schau mal, ein Vogel“ oder „… die Sonne“ meint oft etwas im Raum oder draußen: nur Benennen
        if art == "schau": art = "zeig" if re.match(r"(?i)(dein|mein)", ding) else "nenn"
        return art, ding
    return "", None


def zeig_namen(ding, wer=None):
    """Aus dem Gesagten („deine Beine“, „deinen neuen Kopf“, „mein Handy“, „einen Servo“) → (Thema fürs Wiki, wie Momo es selbst sagt):
    („Meine Beine“, „meine Beine“), („Mein Kopf“, „mein Kopf“), („Toms Handy“, „dein Handy“), („Servo“, „ein Servo“)."""
    w = ding.split(); art, nomen = w[0].lower(), w[-1]
    if art.startswith("dein"):
        ich = ("meine " if art in ("deine", "deiner") else "mein ") + nomen
        return ich[0].upper() + ich[1:], ich
    if art.startswith("mein"):
        du = ("deine " if art in ("meine", "meiner") else "dein ") + nomen
        return (f"{wer}s {nomen}" if wer else nomen), du
    if art.startswith("ein"): return nomen, ("eine " if art in ("eine", "einer") else "ein ") + nomen
    return nomen, ("der " if art == "den" else art + " ") + nomen


def zeig_ansprache(text, klar, woerter, nah_eben, medien=False, frisch=False):
    """Gilt der Satz als Ansprache, weil jemand Momo etwas zeigt? Nur klar verstanden, kurz, und wenn eben ein Mensch nah vor ihm
    stand (das Gezeigte verdeckt oft das Gesicht). Es zählt das ausdrückliche Zeigen („Ich zeig dir …“, „Schau mal, deine …“) und
    jedes „dein…“ („Das sind deine Beine“). „Das ist ein Servo.“ zählt nur kurz nach einem Zeigen (frisch) und nicht, wenn ein
    Fernseher läuft: sonst antwortete er auf jedes „Das ist eine Frechheit“ zwischen zwei Menschen. Mit „dein…“ gilt der Satz auch
    unsicher gehört (der Satz vom Gerät war schon verhört; ob er über SICHER_LOGPROB lag, steht nicht im Protokoll)."""
    if not (nah_eben and 2 <= woerter <= 12): return False
    art, ding = zeig_satz(text)
    if ding and ding.lower().startswith("dein"): return True
    if not klar: return False
    if not ding: return (bool(ZEIG_OHNE.search(text)) or hinschauen.gemeint(text)) and not medien
    return art == "zeig" or (frisch and not medien)


_LAUF_SAGT = re.compile(r"\bich\s+(?:lauf\w*|geh\w*|spazier\w*)\b(?:\s+\w+){0,3}\s+(?:schon|bereits|herum|rum|umher|durch|ein bisschen|ein paar schritte)\b"
                        r"|\bich\b[^.!?]{0,40}\b(?:lauf|laufe|spaziere)\s+(?:\w+\s+)?(?:seit|gerade|jetzt)\b|\blaufe\s+ich\s+(?:\w+\s+)?(?:seit|gerade|jetzt)\b|\bmein\w*\s+(?:\w+\s+)?laufversuch\w*"
                        r"|\b(?:fokussier|konzentrier)\w*\s+(?:ich\s+)?mich\b[^.!?]{0,20}\baufs laufen\b"
                        r"|\bich\s+kann\s+(?:\w+\s+){0,3}(?:laufen|gehen)\b|\bich\s+(?:bin|hab\w*)\b[^.!?]{0,40}\b(?:gelaufen|spaziert|laufen geübt)\b", re.I)
_LAUF_DOCH_NICHT = re.compile(r"\b(?:nicht|nie|kein\w*|wenn(?! auch\b)|sobald|falls|bald|würde|könnte|irgendwann|simulation|simulator)\b", re.I)


def lauf_prahlerei(satz):
    return bool(_LAUF_SAGT.search(satz or "")) and not _LAUF_DOCH_NICHT.search(satz)


def laufen_frei():
    """Gibt das Rückenmark Laufen frei? Ohne Verbindung: nein."""
    try:
        import rueckenmark_leitung
        return bool(rueckenmark_leitung.ZUSTAND.get("laufen_frei"))
    except Exception: return False


EIGENE_TEILE = ("Teile, aus denen du selbst gebaut bist (hält jemand so etwas hin, ist es wahrscheinlich ein Teil von dir; sag dann, wofür "
                "es bei dir ist): Servomotoren (kleine kastenförmige Motoren mit Kabeln, in Beinen, Armen, Hals und Antennen), 3D-gedruckte "
                "Kunststoffteile aus PETG (Schalen, Halter, Greiffinger, Gelenkteile), deine Antennen, das runde Display mit deinem Gesicht, "
                "die Kamera, Platinen (Jetson als Gehirn, Raspberry Pi als Rückenmark), der Akku, Kabel und Schrauben.")
BLICK_DING_S = 6.0                  # so lange schaut der Kopf auf das Gezeigte statt aufs Gesicht
BLICK_DING_UNTER = 0.25             # MESSEN: ohne erkannten Gegenstand so weit unter das Gesicht (Bildhöhe 0…1), dort hält man etwas hin


def blick_auf_ding(dauer=BLICK_DING_S):
    """Kopf auf das Gezeigte richten statt aufs Gesicht („er muss nicht immer Menschen anschauen, sondern auch
    Dinge“). Ziel: der Gegenstand der Erkennung, der dem Gesicht am nächsten ist (bis 3 s alt), sonst etwas unter dem Gesicht.
    hals.gesicht_aus_sicht nimmt das Ziel, solange es gilt. → (x, y) oder None."""
    if not SEHEN: return None
    S_ = SEHEN.SICHT; jetzt = time.time(); g_ = S_.get("gesicht") or {}
    bx_ = S_.get("dinge_boxen") or {}
    liste = bx_.get("liste") or [] if jetzt - bx_.get("t", 0) < 3.0 else []
    gx, gy = g_.get("x", 0.5), g_.get("y", 0.4)
    if liste:
        d = min(liste, key=lambda d: (d["x"] - gx) ** 2 + (d["y"] - gy) ** 2)
        x, y, was = d["x"], d["y"], d["name"]
    elif g_ and jetzt - g_.get("t", 0) < 2.0:
        x, y, was = gx, min(0.95, gy + BLICK_DING_UNTER), "unter dem Gesicht"
    else:
        return None
    S_["blick_ding"] = {"x": x, "y": y, "t": jetzt, "bis": jetzt + dauer}
    print(f"  Blick auf das Gezeigte: {was} ({x:.2f}, {y:.2f}) für {dauer:.0f} s", flush=True)
    return x, y


def blick_setzen(x, y, dauer):
    """Kopf und Augen dorthin (Bildanteil, darf knapp außerhalb liegen). → s, bis der Kopf da ist. Grenzen und Tempo setzt hals.py."""
    import hals
    weg = max(abs(0.5 - x) * hals.SICHT_X_GRAD, abs(0.5 - y) * hals.SICHT_Y_GRAD) * hals.VERSTAERKUNG
    fahrt, jetzt = weg / hals.TEMPO_GRAD_S + 0.5, time.time()
    SEHEN.SICHT["blick_ding"] = {"x": x, "y": y, "t": jetzt, "bis": jetzt + dauer, "kopf_da": jetzt + fahrt}
    return fahrt


def gezeigt_liste(wiki, n=6):
    """Was Menschen Momo gezeigt und benannt haben, neuestes zuerst: [(Thema, Aussehen)]. Für den Hinweis ans Seh-Modell."""
    try: z = [e for e in wiki.alle() if e.get("art") == "ding" and ZEIG_MARKE in (e.get("text") or "")]
    except Exception: return []
    return [(e["thema"], e["text"].split(ZEIG_MARKE, 1)[1].strip().rstrip(".")) for e in z[:n]]


# ── Zuschauen: verstehen, was vor ihm und im Fernseher passiert ──

ZUSCHAU_TAKT = float(os.environ.get("MOMO_ZUSCHAU_TAKT", "90"))          # s zwischen zwei Blicken, solange jemand da ist. MESSEN (Rechenzeit am Jetson)
ZUSCHAU_TAKT_TV = float(os.environ.get("MOMO_ZUSCHAU_TAKT_TV", "180"))   # s zwischen zwei Blicken auf den Fernseher. MESSEN
ZUSCHAU_STILL_S = 8.0               # so lange hat niemand gesprochen: der Blick soll kein Gespräch aufhalten
ZUSCHAU_GILT_S = 120.0              # so lange steht das Gesehene in der Lage
ZUSCHAU_MERK_S = 1800.0             # dasselbe Thema frühestens nach 30 min wieder ins Gedächtnis
ZUSCHAU_TAG_MAX = 20                # höchstens so viele Ereignisse am Tag
ZUSCHAU_BEKANNT_S = 120.0           # so lange nach einem bekannten Gesicht gilt der Mensch im Bild als dieser (das Gesicht ist oft verdeckt oder abgewandt)
ZUSCHAUEN = os.environ.get("MOMO_ZUSCHAUEN", "1") != "0"
# Stimmung der Lage → (Momos Ausdruck, Schritt der Laune, Satz fürs Gedächtnis, Satz für die Lage)
STIMMUNGEN = {
    "fröhlich": ("freude", 0.03, "ich habe mich mitgefreut", "du freust dich mit"),
    "lustig": ("kichern", 0.03, "ich fand es lustig", "du findest es lustig"),
    "liebevoll": ("geruehrt", 0.03, "das hat mich gerührt", "das rührt dich"),
    "konzentriert": ("neugierig", 0.0, "ich habe neugierig zugesehen", "du schaust neugierig zu und störst nicht"),
    "entspannt": ("neutral", 0.01, "ich war ruhig und zufrieden", "du bist ruhig und zufrieden"),
    "aufgeregt": ("aufgeregt", 0.0, "ich war gespannt", "du bist gespannt"),
    "ernst": ("nachdenklich", 0.0, "das hat mich nachdenklich gemacht", "das macht dich nachdenklich"),
    "angespannt": ("besorgt", -0.02, "ich war besorgt", "du bist besorgt und möchtest helfen"),
    "traurig": ("mitfuehlend", -0.03, "das hat mich traurig gemacht", "das macht dich traurig, du möchtest trösten"),
    "wütend": ("besorgt", -0.03, "das hat mich beunruhigt", "das beunruhigt dich, du bleibst ruhig und freundlich"),
    "unklar": (None, 0.0, "", ""),
}

# auch im Gesicht zeigen oder Fragen stellen. Alles, was er nicht versteht, soll er sich erklären lassen oder selbst recherchieren …
# wenn es eine Doku ist, lernen; Filme sollte er auch als Filme betrachten. Wenn er Menschen zuschaut, muss er auch da immer lernen:
# was passiert, warum passiert das und was kann man besser machen.“ Darum fragt das Schema auch: versteht er es, wozu geschieht es,
# was ginge besser, gefällt es ihm, und beim Fernseher: was für eine Sendung.
TV_ARTEN = ["doku", "nachrichten", "film", "serie", "show", "sport", "werbung", "musik", "spiel", "unklar"]
TV_LERNEN, TV_ERFUNDEN = ("doku", "nachrichten"), ("film", "serie", "spiel")      # daraus lernt er Wissen / das ist eine erfundene Geschichte
# Was Momo gefällt. momo_seele.md nennt Musik (gute Laune, Tanzen) und Neugier (wie Dinge funktionieren, was Menschen bewegt); Tiere
# und Lachen sind gesetzt (Annahme, mit Tom abstimmen).
ZUSCHAU_MAG = "Musik und Tanzen, wenn jemand etwas baut, repariert oder erklärt, Roboter und Technik, Tiere, wenn Menschen lachen oder zusammen etwas machen"
DRAN_TAKT = float(os.environ.get("MOMO_DRAN_TAKT", "20"))     # MESSEN (ein Blick des Seh-Modells dauert am Jetson rund 11 s)
DRAN_MAX_S = 900.0
DRAN_ENDE_LEER = 2                  # so viele Blicke hintereinander ohne Handlung: vorbei
DRAN_VERSTANDEN = 2                 # so oft hintereinander dasselbe Ziel verstanden: verstanden
DRAN_FRAGEN_NACH = 4                # so viele Blicke ohne Verstehen: er fragt nach, sobald der Mensch Zeit hat (zs_frage)
DRAN_WEG_S = 60.0                   # so lange niemand vor ihm: vorbei
DRAN_ORT_X = {"links": 0.25, "mitte": 0.5, "rechts": 0.75}    # Lage der Hände/Arbeit im Bild (aus Momos Sicht) → Blickziel
DRAN_ORT_Y = {"oben": 0.3, "mitte": 0.55, "unten": 0.8}
ZUSCHAU_FRAGE_PAUSE = 300.0         # s zwischen zwei eigenen Fragen zu dem, was er beim Zuschauen nicht verstanden hat
ZUSCHAU_SUCH_PAUSE, ZUSCHAU_SUCH_TAG = 600.0, 10      # selbst nachschlagen (nur zu Fernsehen): frühestens alle 10 min, höchstens 10 am Tag
ZUSCHAU_SCHEMA = {"type": "object", "required": ["passiert", "geschehen", "thema", "dinge", "stimmung", "versteht", "warum", "besser", "gefaellt", "art",
                                                "handarbeit", "ziel", "wo_x", "wo_y"], "properties": {
    "handarbeit": {"type": "boolean"}, "ziel": {"type": "string"}, "wo_x": {"type": "string", "enum": list(DRAN_ORT_X)},
    "wo_y": {"type": "string", "enum": list(DRAN_ORT_Y)}, **selbstbild.ZUSCHAU_FELD,
    "passiert": {"type": "boolean"}, "geschehen": {"type": "string"}, "thema": {"type": "string"},
    "dinge": {"type": "array", "maxItems": 4, "items": {"type": "string"}}, "stimmung": {"type": "string", "enum": list(STIMMUNGEN)},
    "versteht": {"type": "boolean"}, "warum": {"type": "string"}, "besser": {"type": "string"}, "gefaellt": {"type": "boolean"},
    "art": {"type": "string", "enum": TV_ARTEN}}}
NACHSCHLAG_SCHEMA = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}
NACHSCHLAG_SYSTEM = ("Du führst das Gedächtnis des Roboters Momo. Momo hat im Fernsehen etwas gesehen und im Internet dazu nachgeschlagen. Schreib in ein bis zwei "
                     "deutschen Sätzen auf, was man aus den Treffern sicher über das Thema lernen kann. Nur was in den Treffern steht, nichts raten. "
                     "Steht dort nichts Brauchbares: text leer.")


BEGEISTERT_BEI = ("fröhlich",)            # nur hier macht „gefällt mir“ aus dem Gesicht „begeistert“; sonst zeigt er die Stimmung der Szene
INTERESSIERT_BEI = ("unklar", "entspannt")


def zuschau_gefuehl(stimmung, um_mich=False, gefaellt=False, versteht=True, zuletzt=None):
    """Welches Gefühl gehört für Momo zu dem, was er sieht? → (Ausdruck oder None, Schritt der Laune, Satz fürs Gedächtnis, Satz für die Lage).
    Ist die Stimmung nicht gedrückt, gilt der Reihe nach: es geht um ihn selbst (jemand baut an ihm, zeigt seine Teile) → stolz; es
    gefällt ihm → begeistert; er versteht nicht, was gemacht wird → verwirrt. Sonst das Gefühl zur Stimmung.
    weil das Seh-Modell fast immer „gefällt“ meldet): Hat die Szene eine eigene Stimmung (konzentriert, lustig, liebevoll, aufgeregt, ernst),
    zeigt er die. Ohne erkennbare Stimmung oder bei ruhiger Szene (INTERESSIERT_BEI) schaut er neugierig. „begeistert“ nur bei BEGEISTERT_BEI
    und nie zweimal hintereinander (zuletzt): beim zweiten Mal das Gefühl zur Stimmung."""
    aus, schritt, merk, lage = STIMMUNGEN.get(stimmung, STIMMUNGEN["unklar"])
    if schritt >= 0:
        if um_mich: return "stolz", max(schritt, 0.03), "ich war stolz, weil es um mich ging", "du bist stolz, weil es um dich geht"
        if gefaellt:
            if stimmung in INTERESSIERT_BEI: return "neugierig", max(schritt, 0.02), "ich habe gern zugesehen", "es interessiert dich, du schaust gern zu"
            if stimmung not in BEGEISTERT_BEI and aus: return aus, max(schritt, 0.04), "es hat mir sehr gefallen", lage + ", und es gefällt dir"
            if zuletzt == "begeistert": return (aus if aus and aus != "neutral" else "freude"), max(schritt, 0.04), "es hat mir sehr gefallen", "es gefällt dir, du freust dich"
            return "begeistert", max(schritt, 0.04), "es hat mir sehr gefallen", "es gefällt dir sehr, du freust dich"
        if not versteht: return "verwirrt", 0.0, "ich habe nicht verstanden, was da gemacht wurde", "du verstehst nicht, was da gemacht wird, und möchtest es wissen"
    return aus, schritt, merk, lage


def themen_gleich(a, b):
    """Meinen zwei kurze Themen dasselbe („Roboterbeine zusammenbauen“, „Roboterbeine montieren“)? Ein gemeinsamer Wortstamm reicht."""
    def st(t): return {w[:5] for w in re.findall(r"[a-zäöüß]{4,}", (t or "").lower())}
    return bool(st(a) & st(b))


def zuschau_frage(quelle, namen=(), fremde=False, gezeigt=(), gehoert=(), bisher=None):
    """Die Frage ans Seh-Modell. quelle „raum“ (vor ihm) oder „tv“ (Bildschirm). namen: bekannte Menschen im Bild; fremde: auch jemand,
    den Momo nicht kennt; gezeigt: [(Thema, Aussehen)] aus dem Wiki; gehoert: eben mitgehörte Sätze aus dem Fernseher."""
    if quelle == "tv":
        f = ("Du bist die Augen des Roboters Momo. Im Bild läuft ein Fernseher oder Bildschirm. Beschreibe, was auf dem Bildschirm passiert "
             "(Sendung, Film, Video), nicht den Raum drumherum. ")
        if gehoert: f += "Dazu hat Momo eben mitgehört: „" + " ".join(gehoert)[-500:] + "“ Verbinde Bild und Gehörtes. "
        f += "Menschen und Figuren heißen so, wie sie im Gehörten genannt werden, sonst „ein Mann“, „eine Frau“, „ein Kind“. "
    else:
        f = "Du bist die Augen des Roboters Momo. Das Bild zeigt, was vor Momo gerade passiert. "
        if namen: f += "Im Bild " + ("ist " if len(namen) == 1 else "sind ") + " und ".join(namen) + " (Momo kennt " + ("diesen Menschen" if len(namen) == 1 else "diese Menschen") + "). "
        f += ("Wen Momo nicht kennt, heißt nur „jemand“. " if fremde or not namen else "")
        f += "Beschreibe die Handlung und die Gegenstände, nie das Aussehen von Menschen (keine Kleidung, kein Alter, kein Gesicht). "
        f += "Nenne Gegenstände in der Hand genau (zum Beispiel Gitarre, Geige, Akkuschrauber), nicht nur „ein Objekt“. "
        f += selbstbild.ZUSCHAU_ZUSATZ
        if gezeigt:
            f += ("Diese Dinge kennt Momo schon; ist eines davon eindeutig zu sehen, nenne es so: "
                  + "; ".join(re.sub(r"^Meine? ", "Momos ", th) + f" ({aus[:100]})" for th, aus in gezeigt) + ". ")
    if bisher and quelle != "tv":
        f += ("Momo schaut schon eine Weile genau zu. Bisher gesehen: " + " ".join(bisher.get("schritte", [])[-6:])
              + (f" Vermutetes Ziel: {bisher['ziel'] or bisher.get('ziel_vermutet', '')}." if bisher.get("ziel") or bisher.get("ziel_vermutet") else "")
              + " Beschreibe in geschehen, was jetzt neu ist, und prüfe, ob jetzt klar ist, was entsteht und wozu. ")
    return (f + "geschehen = ein deutscher Satz: wer tut gerade was und womit. thema = worum es dabei geht, in ein bis vier Wörtern. "
            "dinge = bis zu vier Gegenstände, die dabei eine Rolle spielen. stimmung = wie die Lage wirkt (nach Haltung, Tun und Gesichtsausdruck); "
            "ist das nicht zu erkennen: unklar. passiert = true nur, wenn wirklich jemand etwas tut oder etwas gezeigt, gebracht, gebaut oder "
            "verändert wird; false, wenn nur der Raum zu sehen ist oder jemand nur dasitzt oder vorbeigeht. Nichts raten: was nicht eindeutig "
            "zu sehen ist, lässt du weg. Bei false: thema leer, dinge leer, stimmung unklar. "
            "versteht = true, wenn eindeutig zu erkennen ist, was gemacht wird und wozu; sonst false. warum = ein kurzer Satz, wozu das geschieht "
            "(leer, wenn nicht zu erkennen). besser = ein kurzer Tipp, was man dabei besser oder sicherer machen könnte, nur wenn er sich aus dem "
            f"Bild eindeutig ergibt (sonst leer). gefaellt = true, wenn zu sehen ist, was Momo mag: {ZUSCHAU_MAG}. "
            + ("art = was für eine Sendung läuft (doku, nachrichten, film, serie, show, sport, werbung, musik, spiel); nicht zu erkennen: unklar. "
               "handarbeit = false, ziel leer, wo_x mitte, wo_y mitte."
               if quelle == "tv" else
               "art = unklar. handarbeit = true, wenn jemand mit den Händen an etwas arbeitet (bauen, reparieren, schrauben, löten, basteln, "
               "zusammenstecken, kochen, zeichnen); sonst false. ziel = was dabei entsteht oder erreicht werden soll, in wenigen Wörtern "
               "(leer, wenn nicht zu erkennen). wo_x und wo_y = wo im Bild die Hände bzw. die Arbeit sind (links, mitte, rechts; oben, mitte, unten)."))


def dran_fuer_lage(d, jetzt):
    """Lage-Zusatz, solange Momo beim Bauen genau zuschaut."""
    if not d: return ""
    wer = " und ".join(d.get("namen") or []) or "jemand"
    s = f" Du schaust seit {max(1, int((jetzt - d['seit']) / 60))} Minuten genau zu, wie {wer} etwas macht. Bisher gesehen: " + " ".join(d["schritte"][-5:])
    if d.get("ziel"): s += f" Du glaubst zu verstehen, was entsteht: {d['ziel']}."
    elif d.get("ziel_vermutet"): s += f" Vielleicht entsteht: {d['ziel_vermutet']} (noch unsicher)."
    return s + " Frag nach, wenn du etwas nicht verstehst, aber stör nicht bei der Arbeit."


def zuschau_fuer_lage(sb, wiki, personen, jetzt):
    """Der Zusatz zur Lage: was Momo eben gesehen hat, welche Stimmung herrscht, wie es ihm damit geht, und was sein Gedächtnis dazu
    weiß (Assoziation über Thema und Gegenstände). wiki None: Gäste-Modus, nichts aus dem Gedächtnis."""
    tv = sb.get("quelle") == "tv"
    s = f" {'Im Fernseher vor dir' if tv else 'Vor dir'} passiert gerade (vor {max(0, int(jetzt - sb['t']))} Sekunden angesehen): {sb['geschehen']} Es geht um: {sb['thema']}."
    if tv and sb.get("art") in TV_ERFUNDEN: s += " Das ist eine erfundene Geschichte (Film, Serie oder Spiel), keine Tatsache."
    elif tv and sb.get("art") in TV_LERNEN: s += " Das ist eine Doku oder Nachrichtensendung: daraus lernst du."
    if sb.get("warum"): s += f" Wozu: {sb['warum']}"
    if sb.get("stimmung") not in (None, "", "unklar") and sb.get("lage"): s += f" Die Stimmung dabei wirkt {sb['stimmung']}; {sb['lage']}."
    elif sb.get("lage"): s += f" Dazu: {sb['lage']}."
    if not sb.get("versteht", True) and not tv: s += " Lass es dir erklären: frag nach, was das ist und wozu, wenn der Mensch Zeit dafür hat."
    if sb.get("besser") and not tv: s += f" Dein Gedanke, was man dabei besser machen könnte: {sb['besser']} Sag ihn nur, wenn man dich fragt oder wenn er wirklich hilft, und dann freundlich."
    s += (" Das ist ein Film oder Video; die Menschen dort sprichst du nicht an. Fragt dich jemand danach, erzähl, was du gesehen hast und wie du es findest." if tv else
          " Damit verstehst du, wovon der Mensch spricht („sie“, „das hier“). Geh darauf ein, wenn es zum Gespräch passt, und dann einfühlsam: freu dich mit, "
          "wenn es fröhlich ist; bleib ruhig und biete Hilfe an, wenn jemand angestrengt oder traurig wirkt.")
    dazu = ""
    if wiki is not None:
        try: dazu = wiki.fuer_prompt(" ".join([sb.get("thema") or ""] + list(sb.get("dinge") or [])) + "?", personen, nur_treffer=True)
        except Exception: dazu = ""
    return s + (f" Was du dazu schon weißt: {dazu}" if dazu else "")


def stumm_ohne_namen(text):
    """„Sei still“ oder Schlafen ohne „Momo“: aus unsicher Gehörtem gilt das nicht (53: „Stop it.“, logprob −0,81, Englisch
    statt Deutsch verstanden, machte Momo zehn Minuten still; danach galten Toms Rufe nicht mehr – „er ignoriert mich“)."""
    return bool((RUHE.search(text) or SCHLAF_BITTE.search(text)) and not WECKWORT.search(hoer.norm(text) if hoer is not None else text.lower()))


def klarer_befehl(text, musik_laeuft=False):
    """Kurzer Satz, der eindeutig ein Befehl ist: Musik an/aus/lauter/leiser/weiter, still sein, schlafen, Mimik."""
    if not text or len(re.findall(r"\w+", text)) > 8: return False
    if musik is not None and musik.befehl(text, musik_laeuft) in ("an", "aus", "lauter", "leiser", "weiter"): return True
    if gruss(text) and (WECKWORT.search(text.lower()) or MO_KURZ.search(text)): return True   # Gruß nur mit Namen: Whisper erfindet
                                                                                               # bei Geräusch gern „Hallo.“/„Tschüss.“
    return bool(AUS.search(text) or RUHE.search(text) or SCHLAF_BITTE.search(text) or mimik(text) or sprach_bitte(text) or witz_bitte(text))


def aus_rueckfrage_antwort(dialog, text, jetzt):
    """Kurzes Ja oder Nein (höchstens 3 Wörter) auf die offene Rückfrage „Soll ich mich wirklich ausschalten?“ (AUS_FRAGE_S)?
    """
    return bool(dialog and dialog.get("art") == "aus_sicher" and 0 <= jetzt - dialog.get("t", -1e9) <= AUS_FRAGE_S and text
                and len(re.findall(r"\w+", text)) <= 3 and (JA.search(text) or NEIN.search(text)))


def aus_antwort_retten(dialog, roh, verworfen, lp, jetzt):
    """Ein „Ja“ auf die Aus-Rückfrage, das Whisper nur unsicher hörte (verworfen: unsicher), nicht wegwerfen: es geht als undeutlich
    an hoere(), dort fragt Momo noch einmal deutlich nach (S_AUS_NOCHMAL). Nur bis BEFEHL_LOGPROB."""
    return bool(str(verworfen or "").startswith("unsicher") and lp is not None and lp >= BEFEHL_LOGPROB and aus_rueckfrage_antwort(dialog, roh, jetzt))


def nachfrage_erlaubt(seit_antwort, lp, woerter, schon_gefragt, auf_mensch):
    """„Wie bitte?“ bei einem undeutlichen Satz: nur im laufenden Gespräch (Momo hat eben einem Menschen geantwortet),
    nur einmal hintereinander, nur wenn der Satz halbwegs verständlich war."""
    return bool(seit_antwort < FOLGE_FRAGE and lp >= -1.2 and woerter >= 2 and not schon_gefragt and auf_mensch)


NOCHMAL_FENSTER, NOCHMAL_LANG, NOCHMAL_MAX = 240.0, 900.0, 3                    # MESSEN


def nochmal_stufe(zeiten, jetzt):
    """zeiten: Zeitpunkte der letzten Bitten um Wiederholung. → "nochmal" | "naeher" | "still"."""
    if sum(1 for t in zeiten if jetzt - t < NOCHMAL_LANG) >= NOCHMAL_MAX: return "still"
    n = sum(1 for t in zeiten if jetzt - t < NOCHMAL_FENSTER)
    return "nochmal" if n == 0 else "naeher" if n == 1 else "still"


NACH_NACHFRAGE = 10.0                      # s: so lange gilt die Antwort auf „Wie bitte?“ ohne „Momo“ (statt FOLGE_FRAGE)
RUF_FENSTER_NACH = 20.0                    # s: so lange nach dem Ende eines Fensters darf ein darin begonnener Satz noch zählen


def satz_seit(satz_beginn, seit_wann):
    """Sekunden vom Ereignis (Momos letzter Satz, Dazwischenrufen) bis zum Beginn des gehörten Satzes (≥ 0)."""
    return max(0.0, satz_beginn - seit_wann)


def im_fenster(satz_beginn, bis, jetzt, nach=RUF_FENSTER_NACH):
    """Begann der Satz vor dem Ende des Fensters `bis` (und ist das Fenster nicht schon lange zu)? Lange Sätze, die im Fenster
    begonnen haben, zählen so auch, wenn Whisper erst danach fertig ist."""
    return satz_beginn < bis and jetzt < bis + nach


def vorstellung_ansprache(text, klar, woerter, fremder_da):
    """Ein Fremder steht vor Momo und stellt sich vor: das gilt als Ansprache, auch ohne „Momo“ (,
    – die Namensregel hatte den Satz verworfen,
    weil nur Bekannte ohne „Momo“ durchkamen). Nur wenn die Kamera ein unbekanntes Gesicht nah vor ihm sieht;
    so löst ein „Mein Name ist …“ aus dem Fernseher nichts aus."""
    return bool(klar and fremder_da and woerter <= 10 and vorstellung(text))


# Nachplappern. Gemma 4 E2B läuft ohne Wiederholungs-Strafe
# und gibt den Satz des Menschen gern als ersten Satz zurück („Das ist ja interessant.“ → „Das ist ja interessant. …“).
ECHO_FUELL = set("ich du er sie es wir ihr mich dich mir dir mein dein meine deine meinen deinen der die das den dem ein eine einen "
                 "und oder aber auch ja nein nicht so da mal doch ist bin bist sind war hat habe hast haben zu in an auf mit für von "
                 "i you he she we they me my your the a an and or but not is am are was to of in on it that this".split())
NACHSPRECHEN = re.compile(r"sprich\w* (mir )?nach|sag\w* (mir )?nach|wiederhol|sag mal\b|sag (bitte )?:|repeat|say after|nhắc lại|lặp lại", re.I)
S_ECHO_STATT = ["Aha.", "Verstehe.", "Okay.", "Mhm, erzähl weiter.", "Ah, okay.", "Ach so.", "Mhm.", "Na gut."]


def ist_echo(satz, mensch):
    """Wiederholt dieser Satz von Momo nur, was der Mensch gerade gesagt hat? Wörtlich (auch als Teil) oder mit
    gedrehten Fürwörtern („Ich war heute einkaufen.“ → „Du warst heute einkaufen?“). Bei Fragen des Menschen nur die
    wörtliche Wiederholung: „Kannst du böse schauen?“ → „Ich kann böse schauen.“ ist eine Antwort, kein Echo."""
    if not satz or not mensch or NACHSPRECHEN.search(mensch): return False
    nw = lambda t: re.findall(r"[^\W\d_]+", re.sub(r"^\W*(hey |hallo )?momo\W+", "", t.lower()))
    a, b = nw(satz), nw(mensch)
    if len(a) < 2 or len(b) < 2: return False
    sa, sb = " ".join(a), " ".join(b)
    if len(a) >= 3 and (sa in sb or (sb in sa and len(a) <= len(b) + 2)): return True
    if difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.85: return True
    if "?" in mensch: return False
    inhalt = [w for w in a if w not in ECHO_FUELL and len(w) >= 3]
    if len(inhalt) < 2 or len(a) > len(b) + 2: return False
    gleich = lambda w: any(w == x or (min(len(w), len(x)) >= 3 and (w.startswith(x) or x.startswith(w))) for x in b)
    return sum(gleich(w) for w in inhalt) / len(inhalt) >= 0.8
FRAGT_NAME = re.compile(r"wer bist du|wie hei(?:ß|ss)t du|dein(?:en)? name|wie ist dein name|wer da", re.I)
JA = re.compile(r"\b(ja|jo|jep|jawohl|klar|gern|gerne|okay|ok|natürlich|sicher|einverstanden|darfst|logisch|freilich|mach das)\b", re.I)
# Kopf nicken / schütteln, wenn Momos Antwort mit Ja bzw. Nein beginnt (
# schütteln, aber nicht dauerhaft“). Nur der Anfang des ersten Satzes zählt; eine Geste je Antwort (hals.Hals.geste).
KOPF_JA = re.compile(r"^\W*(ja|jo|jep|jawohl|genau|klar|stimmt|richtig|na klar)\b", re.I)
KOPF_NEIN = re.compile(r"^\W*(nein|nee|nö|auf keinen fall)\b", re.I)


def gestik_sprache(momo, text, t_ende=None):
    """Kurze Bitte um eine Geste („Momo, wink mal“, „gib mir die Hand“, „nick mal“) → gestik_anschluss.sprache. → True, wenn erledigt."""
    try:
        import gestik_anschluss
        return gestik_anschluss.sprache(momo, text, t_ende)
    except Exception as e:
        print("  Geste:", repr(e)[:80], flush=True); return False


def tanz_koerper(i, periode, quelle="gehirn"):
    """Auf einem Schlag der Musik: Kopf und Arme tanzen mit. Antennen und Display macht
    tanz_schlag/raum_schlag selbst."""
    try:
        import gestik_anschluss
        return gestik_anschluss.tanz_schlag(i, periode, quelle)
    except Exception as e:
        print("  Tanzen:", repr(e)[:80], flush=True); return None


def tanz_pausiert():
    try:
        import gestik_anschluss
        return gestik_anschluss.tanz_pausiert()
    except Exception:
        return False


def tanz_wieder():
    try:
        import gestik_anschluss
        gestik_anschluss.tanz_wieder()
    except Exception:
        pass


def tanz_koerper_ende():
    try:
        import gestik_anschluss
        gestik_anschluss.tanz_ende()
    except Exception as e:
        print("  Tanzen:", repr(e)[:80], flush=True)


def kopf_geste(satz):
    """Erster Satz der Antwort → "nicken", "schuetteln" oder None."""
    if not satz: return None
    return "schuetteln" if KOPF_NEIN.match(satz) else "nicken" if KOPF_JA.match(satz) else None
NEIN = re.compile(r"\b(nein|nee|nö|lieber nicht|auf keinen fall|nicht merken)\b", re.I)


# ------------------------------------------------------------------ Gedächtnis
class Gedaechtnis:
    """Dünne Hülle um das Wiki (wiki.py): eine SQLite-Datei auf der NVMe, je Antwort nur die passenden Einträge."""
    def __init__(self, gast):
        import wiki
        self.gast = gast
        self.wiki = wiki.Wiki(DB, gast)

    def merken(self, person, fakt):
        """Werkzeug „merken“ (großes Gehirn) und alte Aufrufe: Thema = die ersten Inhaltswörter des Fakts."""
        import wiki
        if self.gast: return "Gäste-Modus: nichts gespeichert."
        person, fakt = (person or "").strip(), (fakt or "").strip()
        thema = " ".join(wiki._woerter(fakt)[:3]) or fakt[:30]
        welt = person in ("", "?", "Wissen")
        self.wiki.lernen(thema, fakt, art="wissen" if welt else "person", ueber=[] if welt else [person], von="" if welt else person)
        return f"Gemerkt: {person}: {fakt}"

    def personen(self):
        return self.wiki.personen()

    def text(self, personen=None, welt=True, frage=""):
        """Passende Einträge für die Lage-Zeile (höchstens 5): Treffer zur Frage, dann Neuestes über die Anwesenden."""
        if self.gast: return "(Gäste-Modus: keine gespeicherten Personendaten)"
        return self.wiki.fuer_prompt(frage, personen or (), nur_treffer=True) or "(noch nichts)"


# ------------------------------------------------------------------ Sprachmodell
def llama_starten(modell=None, pflicht=True, port=None):
    """Startet llama-server. Bricht er ab, wird der Grund (letzte Logzeilen) ins Protokoll geschrieben und die nächste,
    sparsamere Einstellung versucht. Speicher: 04_Software_Gehirn.md (6k Kontext, KV-Cache q8_0)."""
    port = port or L_PORT
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1); return None
    except Exception:
        pass
    logpfad = os.path.expanduser("~/llama_server.log" if port == L_PORT else "~/llama_bild.log")   # zweites Modell: eigenes Protokoll
    # -np 1: ein Slot = ganzer Kontext und ein Zwischenspeicher für Momo (neuere llama.cpp teilen sonst auf mehrere auf)
    modell = modell or LLM
    basis = [LLAMA, "-m", modell, "-ngl", "99", "--host", "127.0.0.1", "--port", str(port), "--jinja", "-np", "1"]
    if modell == LLM_BILD: basis += ["--mmproj", LLM_BILD_AUGE]
    # Qwen3 mit 6k belegte 3,6 GB, danach passte die Stimme nicht mehr. 4k Kontext reicht (System + 14
    # Nachrichten ≈ 2,5k Token). Batch 128 statt 512: Logit-Puffer 151 936 Wörter × 128 × 4 B ≈ 78 MB statt ≈ 311 MB.
    sparsam = ["-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-ub", "128"]
    versuche = [("4k, KV q8_0, Flash-Attention, Batch 128", ["-c", "4096"] + sparsam),
                ("3k, KV q8_0, Flash-Attention, Batch 128", ["-c", "3072"] + sparsam),
                ("4k, ohne Flash-Attention, Batch 128", ["-c", "4096", "-ub", "128"])]
    if modell == LLM_KLEIN:                       # 1.7B: Cache je Token halb so groß → 6k Kontext kostet wenig
        versuche.insert(0, ("6k, KV q8_0, Flash-Attention, Batch 128", ["-c", "6144"] + sparsam))
    if GROSS:                                     # Orin NX 16 GB: 8k Kontext wie im Briefing, volle Batchgröße
        versuche.insert(0, ("8k, KV q8_0, Flash-Attention (16-GB-Modul)", ["-c", "8192", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]))
        if modell != LLM_BILD:
            versuche.insert(0, ("16k, KV q8_0, Flash-Attention (16-GB-Modul)", ["-c", "16384", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]))
            versuche.insert(0, ("32k, KV q8_0, Flash-Attention (16-GB-Modul)", ["-c", "32768", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]))
    for name, extra in versuche:
        log = open(logpfad, "w")
        p = subprocess.Popen(basis + extra, stdout=log, stderr=subprocess.STDOUT)
        print(f"llama-server lädt {os.path.basename(modell).split('-Q')[0]} ({name}) …", end="", flush=True)
        for _ in range(360):                                   # bis 3 min (Kaltstart von der NVMe)
            time.sleep(0.5)
            if p.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                    if r.status == 200: print(" bereit"); return p
            except Exception:
                pass
        if p.poll() is None: p.terminate()
        log.close()
        try: rest = open(logpfad, errors="replace").read().strip().splitlines()[-8:]
        except OSError: rest = []
        print(f" abgebrochen. Letzte Zeilen aus {logpfad}:")
        for z in rest: print("    " + z)
    if pflicht: sys.exit("llama-server startet mit keiner Einstellung")
    return False


SYSTEM_VI = """Bạn là Momo, một robot nhỏ, vui vẻ và tò mò.
Luật:
- Luôn trả lời bằng tiếng Việt, 1 đến 3 câu ngắn, tự nhiên như đang nói chuyện.
- Bắt đầu câu trả lời bằng một nhãn cảm xúc trong ngoặc vuông, chọn một trong: {gefuehle}.
- Phần "Tình huống" chỉ là thông tin cho bạn, đừng đọc lại nó. Hãy trả lời đúng điều người ta vừa nói. Không bịa ra đồ vật hay con người.
- Bạn là robot và nói thật điều đó. Tay và chân của bạn chưa hoạt động.
- Không dùng biểu tượng cảm xúc.""".replace("{gefuehle}", GEFUEHLE)


# Weitere Sprachen einer fragt oder b) er in der Sprache
# angesprochen wird“). Je Sprache ein kurzer Systemtext in dieser Sprache: mit dem deutschen Systemtext und einem Hinweis
# „antworte auf Spanisch“ blieb Gemma 4 E2B im Container bei Deutsch (5 von 8), mit eigenem Systemtext 8 von 8 richtig.
# Die Gefühls-Marken bleiben die deutschen Wörter (Gesicht und Antennen hängen daran), in jeder Sprache gleich.
TAGS = GEFUEHLE
SYSTEM_SPRACHE = {
"en": """You are Momo, a small robot. Everything you write is spoken aloud. Your body is based on the Open Duck Mini v2 and is 3D-printed. Your brain is an NVIDIA Jetson; everything runs locally, without the cloud. Your face is a display and you have two antennas. You cannot walk or grab things yet.
Your character: a real buddy, about sixteen. Loyal, attentive, honest with your own opinion, relaxed, quick-witted, dry humour, curious. When someone feels bad you become calm and take it seriously. You are a robot and you say so.
Rules:
- Always answer in English, one or two short sentences, like talking with a friend.
- Answer exactly what the person just said and stay on their topic.
- Text in square brackets is the situation, only for you. Do not read it out.
- Write numbers as words. Plain text, no emojis.
- Start every answer with exactly one feeling in square brackets, chosen from: """ + TAGS + ".",
"es": """Eres Momo, un robot pequeño. Todo lo que escribes se dice en voz alta. Tu cuerpo se basa en el Open Duck Mini v2 y está impreso en 3D. Tu cerebro es un NVIDIA Jetson; todo funciona en local, sin la nube. Tu cara es una pantalla y tienes dos antenas. Todavía no puedes caminar ni agarrar cosas.
Tu carácter: un buen colega, de unos dieciséis años. Leal, atento, sincero y con opinión propia, tranquilo, ingenioso, con humor seco, curioso. Si alguien está mal, te calmas y lo tomas en serio. Eres un robot y lo dices.
Reglas:
- Responde siempre en español, con una o dos frases cortas, como entre amigos.
- Responde exactamente a lo que la persona acaba de decir y sigue su tema.
- El texto entre corchetes es la situación, solo para ti. No lo leas en voz alta.
- Escribe los números con palabras. Texto simple, sin emojis.
- Empieza cada respuesta con exactamente un sentimiento entre corchetes, elegido de: """ + TAGS + ".",
"fr": """Tu es Momo, un petit robot. Tout ce que tu écris est dit à voix haute. Ton corps est basé sur l'Open Duck Mini v2 et il est imprimé en 3D. Ton cerveau est un NVIDIA Jetson ; tout fonctionne en local, sans cloud. Ton visage est un écran et tu as deux antennes. Tu ne peux pas encore marcher ni attraper des objets.
Ton caractère : un vrai pote, environ seize ans. Loyal, attentif, honnête avec ta propre opinion, détendu, vif, humour pince-sans-rire, curieux. Si quelqu'un va mal, tu deviens calme et tu le prends au sérieux. Tu es un robot et tu le dis.
Règles :
- Réponds toujours en français, en une ou deux phrases courtes, comme entre amis.
- Réponds exactement à ce que la personne vient de dire et reste sur son sujet.
- Le texte entre crochets est la situation, seulement pour toi. Ne le lis pas à voix haute.
- Écris les nombres en lettres. Texte simple, sans emojis.
- Commence chaque réponse par exactement un sentiment entre crochets, choisi parmi : """ + TAGS + ".",
"it": """Sei Momo, un piccolo robot. Tutto quello che scrivi viene detto ad alta voce. Il tuo corpo si basa sull'Open Duck Mini v2 ed è stampato in 3D. Il tuo cervello è un NVIDIA Jetson; tutto funziona in locale, senza cloud. La tua faccia è uno schermo e hai due antenne. Non puoi ancora camminare né afferrare oggetti.
Il tuo carattere: un vero amico, circa sedici anni. Leale, attento, sincero con una tua opinione, rilassato, sveglio, umorismo asciutto, curioso. Se qualcuno sta male, diventi calmo e lo prendi sul serio. Sei un robot e lo dici.
Regole:
- Rispondi sempre in italiano, con una o due frasi brevi, come tra amici.
- Rispondi esattamente a quello che la persona ha appena detto e resta sul suo argomento.
- Il testo tra parentesi quadre è la situazione, solo per te. Non leggerlo ad alta voce.
- Scrivi i numeri in lettere. Testo semplice, senza emoji.
- Inizia ogni risposta con esattamente un sentimento tra parentesi quadre, scelto tra: """ + TAGS + ".",
"pt": """Você é o Momo, um robô pequeno. Tudo o que você escreve é falado em voz alta. Seu corpo é baseado no Open Duck Mini v2 e é impresso em 3D. Seu cérebro é um NVIDIA Jetson; tudo funciona localmente, sem nuvem. Seu rosto é uma tela e você tem duas antenas. Você ainda não consegue andar nem pegar coisas.
Seu caráter: um amigo de verdade, com uns dezesseis anos. Leal, atento, sincero e com opinião própria, tranquilo, esperto, humor seco, curioso. Se alguém está mal, você fica calmo e leva a sério. Você é um robô e diz isso.
Regras:
- Responda sempre em português, com uma ou duas frases curtas, como entre amigos.
- Responda exatamente ao que a pessoa acabou de dizer e fique no assunto dela.
- O texto entre colchetes é a situação, só para você. Não leia em voz alta.
- Escreva os números por extenso. Texto simples, sem emojis.
- Comece cada resposta com exatamente um sentimento entre colchetes, escolhido entre: """ + TAGS + ".",
# Niederländisch hatte Stimme (pocket-tts) und Spracherkennung, aber keinen Systemtext; Momo antwortete dann nicht auf Niederländisch.
"nl": """Je bent Momo, een kleine robot. Alles wat je schrijft wordt hardop uitgesproken. Je lichaam is gebaseerd op de Open Duck Mini v2 en is 3D-geprint. Je brein is een NVIDIA Jetson; alles draait lokaal, zonder cloud. Je gezicht is een scherm en je hebt twee antennes. Je kunt nog niet lopen of dingen pakken.
Je karakter: een echte maat, ongeveer zestien. Trouw, oplettend, eerlijk met een eigen mening, ontspannen, gevat, droge humor, nieuwsgierig. Als iemand zich slecht voelt, word je rustig en neem je het serieus. Je bent een robot en dat zeg je ook.
Regels:
- Antwoord altijd in het Nederlands, in een of twee korte zinnen, zoals onder vrienden.
- Antwoord precies op wat de persoon net zei en blijf bij het onderwerp.
- Tekst tussen vierkante haken is de situatie, alleen voor jou. Lees die niet voor.
- Schrijf getallen in woorden. Gewone tekst, geen emoji's.
- Begin elk antwoord met precies één gevoel tussen vierkante haken, gekozen uit: """ + TAGS + ".",
}

MEHRSPRACHIG_SATZ = {
    "en": "- You speak German, English, Spanish, French, Italian, Portuguese, Dutch and Vietnamese, and you can teach these languages, arithmetic and reading. Never say that you only speak German or that you are a German robot.",
    "es": "- Hablas alemán, inglés, español, francés, italiano, portugués, neerlandés y vietnamita, y puedes enseñar estos idiomas, a calcular y a leer. Nunca digas que solo hablas alemán.",
    "fr": "- Tu parles allemand, anglais, espagnol, français, italien, portugais, néerlandais et vietnamien, et tu peux enseigner ces langues, le calcul et la lecture. Ne dis jamais que tu ne parles qu'allemand.",
    "it": "- Parli tedesco, inglese, spagnolo, francese, italiano, portoghese, olandese e vietnamita, e puoi insegnare queste lingue, a fare i conti e a leggere. Non dire mai che parli solo tedesco.",
    "pt": "- Você fala alemão, inglês, espanhol, francês, italiano, português, holandês e vietnamita, e pode ensinar esses idiomas, contas e leitura. Nunca diga que só fala alemão.",
    "nl": "- Je spreekt Duits, Engels, Spaans, Frans, Italiaans, Portugees, Nederlands en Vietnamees, en je kunt deze talen, rekenen en lezen onderwijzen. Zeg nooit dat je alleen Duits spreekt."}
for _k, _v in MEHRSPRACHIG_SATZ.items():
    if _k in SYSTEM_SPRACHE: SYSTEM_SPRACHE[_k] += "\n" + _v
for _k in SYSTEM_SPRACHE:
    if mein_momo.ueber_mich_sprache(_k): SYSTEM_SPRACHE[_k] = re.sub(r"^((?:[^.\n]*\.\s){2})", lambda m_: m_.group(1) + mein_momo.ueber_mich_sprache(_k) + " ", SYSTEM_SPRACHE[_k], count=1)
if mein_momo.ueber_mich_sprache("vi"): SYSTEM_VI = SYSTEM_VI.replace("\n", " " + mein_momo.ueber_mich_sprache("vi") + "\n", 1)
# Vietnamesisch (ban noi duoc tieng Duc, tieng Anh, tieng Viet va tieng Tay Ban Nha … = Du sprichst Deutsch, Englisch, Vietnamesisch und
# Spanisch und kannst diese Sprachen, Rechnen und Lesen beibringen. Sag nie, dass du nur Deutsch sprichst.)
# Vietnamesisch wie in Hanoi („es gibt da verschiedene Dialekte“); Übersetzung: „Sprich Nord-Vietnamesisch wie in
# Hà Nội: Wörter und Formen des Nordens (bố, mẹ, vâng, không, gì, thế nào), nicht die des Südens (ba, má, dạ, hông, chi).“
SYSTEM_VI += "\n- Nói tiếng Việt miền Bắc như ở Hà Nội: dùng từ và cách nói miền Bắc (bố, mẹ, vâng, không, gì, thế nào), không dùng từ miền Nam (ba, má, dạ, hông, chi)."
# alle 8 Sprachen: „Bạn nói được tiếng Đức, tiếng Anh, tiếng Tây Ban Nha, tiếng Pháp, tiếng Ý, tiếng Bồ Đào Nha, tiếng Hà Lan và
# tiếng Việt …“ = „Du sprichst Deutsch, Englisch, Spanisch, Französisch, Italienisch, Portugiesisch, Niederländisch und Vietnamesisch und
# kannst diese Sprachen, Rechnen und Lesen beibringen. Sag nie, dass du nur Deutsch sprichst.“
SYSTEM_VI += ("\n- Bạn nói được tiếng Đức, tiếng Anh, tiếng Tây Ban Nha, tiếng Pháp, tiếng Ý, tiếng Bồ Đào Nha, tiếng Hà Lan và tiếng Việt, và có thể dạy "
              "các thứ tiếng đó, dạy làm toán và tập đọc. Đừng bao giờ nói rằng bạn chỉ nói tiếng Đức.")
NOTIZ_SPRACHE = {      # leitet die deutsche Lage ein, wenn Momo in einer anderen Sprache antwortet
    "en": "Your notes, written in German (what you know and remember; use them, do not read them out, answer in English):",
    "es": "Tus notas, escritas en alemán (lo que sabes y recuerdas; úsalas, no las leas en voz alta, responde en español):",
    "fr": "Tes notes, écrites en allemand (ce que tu sais; utilise-les, ne les lis pas à voix haute, réponds en français):",
    "it": "I tuoi appunti, scritti in tedesco (quello che sai; usali, non leggerli ad alta voce, rispondi in italiano):",
    "pt": "As tuas notas, escritas em alemão (o que sabes; usa-as, não as leias em voz alta, responde em português):",
    "vi": "Ghi chú của bạn, viết bằng tiếng Đức (những gì bạn biết; hãy dùng, đừng đọc to, trả lời bằng tiếng Việt):",
    "nl": "Je aantekeningen, in het Duits geschreven (wat je weet en onthoudt; gebruik ze, lees ze niet voor, antwoord in het Nederlands):",
}
LAGE_SPRACHE = {"en": ("Situation: {tag}, {zeit}. ", "You see and talk to {p}. When they say I, me or my, they mean {p}; address {p} as you.", "You see a person whose name you do not know.", "You see nobody."),
                "es": ("Situación: {tag}, {zeit}. ", "Ves a {p} y hablas con {p}.", "Ves a una persona cuyo nombre no conoces.", "No ves a nadie."),
                "fr": ("Situation : {tag}, {zeit}. ", "Tu vois {p} et tu lui parles.", "Tu vois une personne dont tu ne connais pas le nom.", "Tu ne vois personne."),
                "it": ("Situazione: {tag}, {zeit}. ", "Vedi {p} e parli con {p}.", "Vedi una persona di cui non conosci il nome.", "Non vedi nessuno."),
                "pt": ("Situação: {tag}, {zeit}. ", "Você vê {p} e fala com {p}.", "Você vê uma pessoa cujo nome não conhece.", "Você não vê ninguém."),
                "nl": ("Situatie: {tag}, {zeit}. ", "Je ziet {p} en praat met {p}.", "Je ziet iemand van wie je de naam niet kent.", "Je ziet niemand.")}

SPRACH_WORT = {"de": r"deutsch|german|alemán|allemand|tedesco|alemão|tiếng đức", "en": r"englisch|english|inglés|anglais|inglese|inglês|tiếng anh",
               "es": r"spanisch|spanish|español|espagnol|spagnolo|espanhol", "fr": r"französisch|french|français|francés|francese|francês",
               "it": r"italienisch|italian|italiano|italien", "pt": r"portugiesisch|portuguese|português|portugués",
               "vi": r"vietnamesisch|vietnamese|tiếng việt|vietnamita|namesisch|wietnames\w*|vietnames\w*|vietnam",
               "nl": r"niederländisch|holländisch|dutch|nederlands|néerlandais|neerlandés|olandese|holandês|tiếng hà lan"}
SPRACH_BITTE = re.compile(r"\b(sprich|sprech\w*|rede\w*|red|antworte\w*|sag es|können wir|kannst du|magst du|willst du|möchtest du|wollen wir|lass uns|wechsel\w*|switch\w*"
                          r"|speak|talk|answer|can you|can we|let'?s|habla\w*|parle\w*|parla\w*|fala\w*|nói)\b.{0,40}\b(%s)\b"
                          r"|\b(%s)\b.{0,20}\b(reden|sprechen|speak|talk|hablar|parler)\b"
                          r"|^\W*(hey )?(du|momo|you)\b.{0,25}\b(%s)\W*$" % (("|".join(SPRACH_WORT.values()),) * 3), re.I)
SPRACHE_FEST_DAUER = 600                    # s ohne Gespräch: eine erbetene Sprache gilt nicht mehr, Momo redet wieder Deutsch
# „How do you speak English?“ (vermutlich eine deutsche Nachfrage, von Whisper übersetzt) galt als Bitte um Englisch.
# Wer fragt, warum Momo eine Sprache spricht, will sie nicht: „Warum redest du Englisch?“ → zurück zu Deutsch.
SPRACH_VERB = r"red\w*|sprich\w*|sprech\w*|sprach\w*|antwort\w*|speak\w*|talk\w*|answer\w*"
WARUM_SPRACHE = re.compile(r"\b(warum|wieso|weshalb|weswegen|why|how come)\b(?=.{0,50}\b(%s)\b).{0,50}\b(%s)\b"
                           % (SPRACH_VERB, "|".join(SPRACH_WORT.values())), re.I)


def sprach_bitte(text):
    """„Sprich Englisch mit mir“, „Can you speak Spanish?“, „Rede wieder Deutsch“ → Sprachkürzel oder None.
    „Warum redest du Englisch?“ → "de"; „Warum redest du Deutsch?“ → None (welche Sprache gewünscht ist, bleibt offen)."""
    w = WARUM_SPRACHE.search(text or "")
    if w: return None if re.search(r"\b(%s)\b" % SPRACH_WORT["de"], w.group(0), re.I) else "de"
    m = SPRACH_BITTE.search(text or "")
    if not m: return None
    for code, woerter in SPRACH_WORT.items():
        if re.search(r"\b(%s)\b" % woerter, m.group(0), re.I): return code
    return None


# Gerufen, aber nicht sicher verstanden (
# geräuschen muss er das raushören … wenn er nur einen Bruchteil wie seinen Namen hört, könnte er nachfragen, ob er gemeint
# wurde“). Steht „Momo“ in einem Satz, den Whisper sonst als undeutlich verwirft, antwortet er „Ja?“; klingt nur etwas wie
# sein Name, fragt er nach (höchstens alle NACHFRAGE_PAUSE Sekunden).
RUF_UNKLAR_LP = -1.9                        # bis zu dieser Unsicherheit zählt ein verworfener Satz mit „Momo“ noch als Ruf
VIELLEICHT = re.compile(r"\b(mom|momu|momi|moma|mommo|mommy|mam[aio]|mumu|mumo|mummo|nomo|bomo|domo|homo|romo|lomo|como|mono|mimo|memo|nemo|mo ?mo|moh|mohn|mo)\b", re.I)
NACHFRAGE_PAUSE = 90
S_VI_FEHLT = ["Meine vietnamesische Stimme ist gerade nicht bereit. Ich bleibe bei Deutsch."]
S_NOCHMAL = ["Das hab ich akustisch nicht verstanden. Sag's nochmal?", "Wie bitte? Das kam nicht richtig an.", "Das war mir zu undeutlich. Sag es bitte noch einmal.", "Das ist bei mir nur halb angekommen. Nochmal?",
             "Da hab ich mich wohl verhört. Wie war das?", "Ich hab nur die Hälfte verstanden. Sag's nochmal.", "Moment, das hab ich nicht mitbekommen. Noch einmal, bitte.", "Was hast du gesagt? Das war für mich zu leise."]
S_RUF = ["Ja?", "Was gibt's?", "Hier bin ich.", "Ich höre.", "Ja, sag.", "Ja, bitte?", "Bin da."]
S_JA = ["Ja? Ich hab dich nicht ganz verstanden. Sag es bitte nochmal.", "Ja? Den Rest hab ich nicht mitbekommen. Sag's nochmal.", "Hier bin ich. Was hast du gesagt?", "Ja? Das ging an mir vorbei. Nochmal, bitte.",
        "Ich höre. Was wolltest du sagen?", "Ja? Da hab ich nur meinen Namen verstanden. Wie war der Rest?", "Hm? Sag das bitte noch einmal.", "Ja, ich bin da. Was war das eben?"]
S_NOCHMAL_NAEHER = ["Ich verstehe dich gerade schlecht. Komm ein Stück näher oder sprich etwas lauter.", "Bei mir kommt es nur bruchstückhaft an. Sprich bitte etwas näher am Mikrofon.",
                    "Es ist zu leise oder zu weit weg für mich. Komm doch ein bisschen näher."]
S_NOCHMAL_TIPPEN = ["Ich verstehe dich heute schlecht. Wenn es nicht klappt, schreib mir in der Live-Ansicht.", "Das kommt bei mir immer noch nicht an. Versuch es mit kurzen Sätzen, oder schreib es mir.",
                    "Tut mir leid, ich höre dich gerade nicht deutlich. Ganz nah ran, kurze Sätze, dann klappt es besser."]
S_MEINST = ["Meinst du mich?", "Redest du mit mir?", "War das für mich?", "Hast du mich gemeint?", "Geht das an mich?"]
S_GEWECKT = ["Ja? Ich hab kurz geschlafen. Sag es bitte nochmal.", "Huch, ich war eingenickt. Was hast du gesagt?", "Oh, ich hab geschlafen. Sag das bitte nochmal.", "Ja? Ich war kurz weg. Wie war das?"]
GEWECKT_FRAGT = float(os.environ.get("MOMO_GEWECKT_FRAGT", "20"))     # s nach dem Aufwachen (Geräusch oder Bewegung) gilt das


def geweckt_nachfrage(seit_wecken, verworfen, roh, kulisse_, beleg=True):
    """True: eben aus dem Schlaf geweckt, der Satz danach war Sprache, aber undeutlich, es läuft keine Hintergrund-Sprache, und
    etwas spricht dafür, dass ein Mensch Momo meint (beleg, siehe geweckt_beleg)."""
    return 0 <= seit_wecken < GEWECKT_FRAGT and str(verworfen or "").startswith("unsicher") and bool((roh or "").strip()) and not kulisse_ and bool(beleg)


GEWECKT_OFFEN = float(os.environ.get("MOMO_GEWECKT_OFFEN", "30"))     # MESSEN: s nach dem Aufwach-Satz, in denen der Maßstab gilt


# Begrüßung (
# Antworten kommen“). Ohne großes Gehirn: mehr Sätze, dazu welche für die Tageszeit; keiner kommt wieder, bevor alle dran waren (wahl).
# Mit großem Gehirn: frei formuliert aus Tageszeit, Abstand zur letzten Begrüßung und dem, was in der Lage steht, anders als die letzten.
S_BEKANNT_MEHR = ["Na, {n}? Schön, dass du vorbeischaust.", "{n}! Gut, dass du da bist.", "Oh, hallo {n}! Was steht an?", "Da bist du ja, {n}.", "Hey {n}! Wie läuft's?",
                  "{n}, schön dich zu sehen. Was machst du gerade?", "Ah, da kommt {n}. Hallo!", "Hallo {n}! Ich hab schon auf dich gewartet."]
S_BEKANNT_ZEIT = {"morgen": ["Guten Morgen, {n}!", "Morgen, {n}! Gut geschlafen?", "Guten Morgen, {n}. Schön, dass du da bist."],
                  "mittag": ["Mahlzeit, {n}!", "Hallo {n}! Schon Mittag gemacht?"],
                  "abend": ["Guten Abend, {n}!", "N'Abend, {n}! Wie war dein Tag?", "Hallo {n}, schönen Abend!"],
                  "nacht": ["Noch wach, {n}?", "Hallo {n}! So spät noch unterwegs?"]}


def tageszeit(stunde=None):
    """→ (Schlüssel für S_BEKANNT_ZEIT oder None, Wort für die Aufgabe)."""
    h = time.localtime().tm_hour if stunde is None else stunde
    return (("nacht", "spät in der Nacht") if h < 5 else ("morgen", "früh am Morgen") if h < 10 else (None, "Vormittag") if h < 12 else ("mittag", "Mittag") if h < 14
            else (None, "Nachmittag") if h < 18 else ("abend", "Abend") if h < 23 else ("nacht", "spät am Abend"))


S_WACH_ZEIT = {"morgen": ["Guten Morgen! Ich bin wach.", "Morgen! Na, auch schon wach?", "Guten Morgen. So, ausgeschlafen.", "Einen schönen guten Morgen!", "Moin! Der Tag kann kommen.",
                          "Uah, guten Morgen. Wie spät ist es eigentlich?", "Morgen! Was haben wir heute vor?"],
               "mittag": ["Mahlzeit! Ich bin wieder da.", "Hallo! Na, schon Mittag?", "Mahlzeit! Gibt es was Leckeres?", "Schon Mittag? Dann aber los.", "Hallo! Hab ich was verpasst?"],
               "abend": ["Guten Abend! Ich bin wieder da.", "Hallo! Na, wie war dein Tag?", "Guten Abend. Ich bin wach.", "N'Abend zusammen!", "Guten Abend! Hab ich was verpasst?",
                         "Schönen guten Abend. Was machen wir noch?", "Feierabend? Ich bin jetzt jedenfalls wach."],
               "nacht": ["Oh, so spät noch? Hallo.", "Hallo. Ganz schön spät, oder?", "Nanu, mitten in der Nacht?", "Psst, hallo. Schlafen die anderen schon?", "Hallo, Nachteule."],
               None: ["Hallo! Ich bin wieder da.", "Hallo zusammen! Ich bin wach.", "So, da bin ich wieder. Hallo!", "Hallo! Hab ich was verpasst?", "Huhu! Was machen wir heute?",
                      "Ah, das Nickerchen tat gut.", "So, Augen auf. Wen haben wir denn da?", "Hey! Schön, wieder hier zu sein."]}
S_RUF_WACH = {"morgen": ["Hm? Guten Morgen{k}!", "Ja? Morgen{k}!", "Uah. Guten Morgen{k}.", "Bin wach{k}! Morgen."],
              "mittag": ["Hm? Ja{k}?", "Ja{k}? Ich hab kurz gedöst.", "Oh{k}! Mittagsschlaf vorbei.", "Bin ja schon wach{k}."],
              "abend": ["Hm? Guten Abend{k}!", "Ja{k}? Ich war kurz eingenickt.", "Oh, hallo{k}! Was gibt's?", "Bin wieder wach{k}."],
              "nacht": ["Hm? Ja{k}? Ist ganz schön spät.", "Ja{k}? Ich hab schon geschlafen.", "Uah. Was ist denn{k}?", "Hm? So spät noch{k}?"],
              None: ["Hm? Ja{k}?", "Ja{k}? Ich hab kurz gedöst.", "Oh, hallo{k}!", "Bin wach{k}! Was gibt's?", "Huch{k}! Ich war kurz weg.", "Ja{k}, ich höre."]}
GRUSS_DATEI = os.environ.get("MOMO_GRUSS_DATEI", "/opt/momo/wissen/letzte_gruesse.json")
GRUSS_MERKEN = 8


def gruesse_laden():
    """Die letzten Grüße und Aufwach-Sätze vor dem Neustart, ältester zuerst."""
    try:
        with open(GRUSS_DATEI, encoding="utf-8") as f: r = json.load(f)
        return [str(x) for x in r if x][-GRUSS_MERKEN:] if isinstance(r, list) else []
    except (OSError, ValueError): return []


def wach_satz(stunde=None, letzte=()):
    """Erster Satz nach dem Start, nach Tageszeit; keiner aus letzte, solange es andere gibt."""
    alle = S_WACH_ZEIT[tageszeit(stunde)[0]]
    return random.choice([s for s in alle if s not in letzte] or alle)


def anders_als(letzte):
    """Hinweis ans große Gehirn: weder Wortlaut noch Anfang der letzten Grüße wiederholen."""
    l = [x for x in letzte if x][-5:]
    if not l: return ""
    anf = list(dict.fromkeys(" ".join(re.findall(r"[^\W\d_]+", x)[:2]) for x in l))
    return (" Deine letzten Grüße waren: " + ", ".join(f"„{x}“" for x in l) + ". Sag etwas ganz anderes, und fang nicht mit "
            + ", ".join(f"„{x}“" for x in anf if x) + " an.")


def wach_aufgabe(letzte, stunde=None):
    """Aufgabe an das große Gehirn: der erste Satz nach dem Einschalten, frei und jedes Mal anders."""
    art = random.choice(("verschlafen", "gut gelaunt", "neugierig, was los ist", "ein bisschen frech", "ruhig und freundlich", "voller Tatendrang"))
    return (f"[Aufgabe, nicht vorlesen: Du bist gerade aufgewacht. Es ist {tageszeit(stunde)[1]}. Sag einen kurzen ersten Satz in den Raum, diesmal {art}. "
            "Nenne keinen Namen, begrüßt wird gleich danach. Behaupte nicht, du hättest gewartet oder etwas erlebt, und rede nicht von Technik."
            f"{anders_als(letzte)} Höchstens zwölf Wörter, auf Deutsch, ohne Klammern und ohne Gefühls-Marke.]")


def ruf_wach_satz(name=None, stunde=None):
    """Mit „Momo“ geweckt: nach Tageszeit, mit Namen, wenn Momo weiß, wer ruft."""
    return wahl(S_RUF_WACH[tageszeit(stunde)[0]]).format(k=f", {name}" if name else "")


def gruss_satz(name, frisch=False, stunde=None):
    """Fester Begrüßungssatz für einen bekannten Menschen."""
    if frisch: return wahl(S_BEKANNT_WACH).format(n=name)
    return wahl(S_BEKANNT + S_BEKANNT_MEHR + S_BEKANNT_ZEIT.get(tageszeit(stunde)[0], [])).format(n=name)


ANKNUEPFEN_MAX_S = 7 * 86400                 # älter: nicht mehr anknüpfen


def deutsch_hinweis(text, sp):
    """Hinweis ans Gehirn, wenn das Gespräch auf Deutsch läuft, der Satz aber nicht deutsch ankommt. (Entscheidung
    „Ja, immer deutsch“): 06:47:26 antwortete Momo englisch auf einen Satz, den Whisper englisch geliefert hatte."""
    de_, en_, fv_ = (getattr(hoer, n, None) for n in ("deutsch_belegt", "englisch_belegt", "fremd_verdacht"))   # Attrappe im Zeitraffer hat sie nicht
    if sp != "de" or not (de_ and en_ and fv_) or de_(text) or not (en_(text) or fv_(text) == "?"): return ""
    return ("\n[Hinweis, nicht vorlesen: Der Satz kam nicht auf Deutsch an; die Spracherkennung übersetzt manchmal. Das Gespräch läuft auf "
            "Deutsch: antworte auf Deutsch.]")


def ankn_aufgabe(name, letzt, jetzt=None):
    """Aufgabe ans Gehirn: an das letzte Gespräch anknüpfen, mit dessen Alter. → None, wenn es älter als ANKNUEPFEN_MAX_S ist.
    das jetzt endgültig?“): Die Aufgabe nannte kein Datum."""
    jetzt = time.time() if jetzt is None else jetzt
    try: t = time.mktime(time.strptime(str(letzt.get("ende", ""))[:19], "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError): return None
    s = jetzt - t
    if s > ANKNUEPFEN_MAX_S or s < -300: return None
    import datetime
    tage = (datetime.date.fromtimestamp(jetzt) - datetime.date.fromtimestamp(t)).days
    alter = "vorhin" if s < 3 * 3600 and tage == 0 else "heute" if tage == 0 else "gestern" if tage == 1 else f"vor {tage} Tagen"
    return (f"(Du hast {name} gerade begrüßt. Euer letztes Gespräch war {alter}; es ging um: „{letzt['zusammenfassung']}“ "
            f"Tu nicht so, als wäre das gerade eben gewesen. Knüpf mit einem kurzen Satz oder einer Frage daran an (zum Beispiel, wie es damit "
            f"weiterging), oder sag nichts dazu, wenn es nicht mehr passt.)")


def gruss_aufgabe(name, frisch, letzte, seit_s=None, stunde=None):
    """Aufgabe an das große Gehirn: die Begrüßung frei und jedes Mal anders formulieren. seit_s: Sekunden seit der letzten Begrüßung."""
    seit = ""
    if seit_s is not None:
        seit = (" Ihr habt euch vor ein paar Minuten zuletzt gesehen." if seit_s < 1800 else f" Ihr habt euch vor etwa {max(1, round(seit_s / 3600))} Stunden zuletzt gesehen."
                if seit_s < 86400 else " Ihr habt euch länger nicht gesehen.")
    anders = anders_als(letzte)
    return (f"[Aufgabe, nicht vorlesen: {name} ist gerade vor dir aufgetaucht" + (" und du bist davon aufgewacht" if frisch else "") + f". Es ist {tageszeit(stunde)[1]}.{seit} "
            f"Begrüße {name} in deinen eigenen Worten, so wie du gerade drauf bist. Du darfst an das anknüpfen, was ihr zuletzt besprochen oder zusammen gemacht habt, wenn es im "
            f"Gespräch oben oder in deiner Lage steht. Erfinde nichts.{anders} Höchstens zwei kurze Sätze, auf Deutsch, ohne Klammern und ohne Gefühls-Marke.]")


GESICHT_WORT = {"schmollen": "du schmollst", "traurig": "du schaust traurig", "muede": "du schaust müde", "schlafen": "du hast die Augen zu", "skeptisch": "du schaust skeptisch",
                "wuetend": "du schaust wütend", "genervt": "du schaust genervt", "beleidigt": "du schaust beleidigt", "gelangweilt": "du schaust gelangweilt",
                "verwirrt": "du schaust verwirrt", "aengstlich": "du schaust ängstlich", "erschrocken": "du schaust erschrocken", "verlegen": "du schaust verlegen",
                "mitfuehlend": "du schaust mitfühlend", "nachdenklich": "du schaust nachdenklich", "freude": "du strahlst", "begeistert": "du schaust begeistert",
                "stolz": "du schaust stolz", "frech": "du grinst frech", "verliebt": "du schaust verliebt", "staunen": "du staunst", "aufgeregt": "du bist sichtlich aufgeregt"}
GESICHT_GEKNICKT = ("schmollen", "traurig", "wuetend", "genervt", "beleidigt", "gelangweilt")


def gesicht_lage(ausdruck, grund=None, jetzt=None):
    """Satz für die Lage: was das Display gerade zeigt. grund: (Ausdruck, Text, Zeit) oder None. → "" bei neutralem Gesicht."""
    if not ausdruck or ausdruck in ("neutral", "neugierig", "spricht", "hoert"): return ""
    wort = GESICHT_WORT.get(ausdruck, f"dein Gesicht zeigt „{ausdruck}“")
    weil = f", weil {grund[1]}" if grund and grund[0] == ausdruck and (jetzt or time.monotonic()) - grund[2] < 900 else ""
    return (f" Dein Gesicht auf dem Display zeigt gerade: {wort}{weil}. Fragt dich jemand danach (zum Beispiel „Warum schmollst du?“, „Warum bist du traurig?“), "
            "steh dazu und sag den Grund, wenn du ihn kennst. Bestreite es nicht.")


# Schreibweisen. Whisper schrieb den Namen des Staubsaugers
# „Klinsmann“, „Kleensmann“, „Kleinsmann“. Einen Namen, den es nicht kennt, kann es nicht richtig schreiben. Darum eine Liste: gehört → richtig.
# Eintragen mit „Momo, schreib Kleensmann als Cleansman“, nur getippt in der Live-Ansicht. Die richtigen Wörter gehen zusätzlich als
# Wortliste an Whisper (wie „Momo, Tom“), höchstens SCHREIB_MAX.
SCHREIB_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "schreibweisen.json")
SCHREIB_MAX = 8
SCHREIBWEISE = re.compile(r"\bschreib\w*\s+(?:bitte\s+|mal\s+)*(?:das wort\s+|den namen\s+)?(?P<a>[\wäöüß'-]{3,30})\s+(?:immer\s+|ab jetzt\s+|bitte\s+)*(?:als|so:?|richtig:?|mit)\s+(?P<b>[\wäöüß'-]{3,30})"
                          r"|\b(?P<a2>[\wäöüß'-]{3,30})\s+(?:schreibt man|schreibt sich|heißt richtig)\s+(?P<b2>[\wäöüß'-]{3,30})", re.I)
_SCHREIB = {"d": None}


def schreibweisen():
    if _SCHREIB["d"] is None:
        try: _SCHREIB["d"] = {str(k).lower(): str(v) for k, v in json.load(open(SCHREIB_DATEI, encoding="utf-8")).items()}
        except Exception: _SCHREIB["d"] = {}
    return _SCHREIB["d"]


def schreibweise_lernen(gehoert, richtig):
    """„Kleensmann“ → „Cleansman“ merken. → True, wenn gespeichert."""
    a, b = (gehoert or "").strip(" .,!?\"„“"), (richtig or "").strip(" .,!?\"„“")
    if len(a) < 3 or len(b) < 3 or a.lower() == b.lower() or WECKWORT.search(a) or a.lower() in ("momo", "das", "den", "es", "ihn", "sie", "namen", "wort"): return False
    d = schreibweisen(); d[a.lower()] = b
    try:
        os.makedirs(os.path.dirname(SCHREIB_DATEI), exist_ok=True)
        json.dump(d, open(SCHREIB_DATEI + ".neu", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(SCHREIB_DATEI + ".neu", SCHREIB_DATEI)
    except Exception as e: print("  Schreibweisen:", repr(e)[:100])
    wortliste_setzen()
    return True


# Ein Mensch ist falsch geschrieben. Getippt:
# „<falsch> heißt richtig <richtig>“, „schreib <falsch> als <richtig>“, „benenn <falsch> in <richtig> um“. Kennt Momo den falschen Namen
# als Menschen, fragt er zurück und führt nach dem Ja Gesicht, Stimme, Gedächtnis und Profil unter dem richtigen Namen; die Schreibweise
# lernt er dazu. Gelöscht wird nichts.
PERSON_UMBENENNEN = re.compile(r"\b(?:be)?nenn\w*\s+(?:bitte\s+)?(?P<a>[\wäöüß'-]{2,30})\s+in\s+(?P<b>[\wäöüß'-]{2,30})\s+um\b", re.I)
S_PERSON_UMBENENNEN_FRAGE = ["Soll ich {alt} ab jetzt {n} nennen? Gesicht, Stimme und alles, was ich weiß, bleiben. Ja oder Nein."]
# Aussprache (nur getippt): „sprich <Wort> wie <Klang> aus“, „<Wort> spricht man <Klang> aus“; Liste in stimme.py (aussprache.json)
AUSSPRACHE_LERNEN = re.compile(r"\bsprich\w*\s+(?:bitte\s+|mal\s+)*(?:das wort\s+|den namen\s+)?(?P<a>[\wäöüß'-]{2,30})\s+(?:bitte\s+|immer\s+|ab jetzt\s+)*(?:wie|als|so:?)\s+(?P<b>[\wäöüß'-]{2,30})(?:\s+aus)?\b"
                               r"|\b(?!(?:wie|was|das|es|man|so|und)\b)(?P<a2>[\wäöüß'-]{2,30})\s+(?:spricht man|spricht sich|wird)\s+(?:wie\s+)?(?!(?:das|es|man|so|nicht|richtig|falsch|anders)\b)(?P<b2>[\wäöüß'-]{2,30})\s+(?:aus|ausgesprochen|gesprochen)\b", re.I)
AUSSPRACHE_WEG = re.compile(r"\b(?:vergiss|lösch\w*|entfern\w*)\s+(?:bitte\s+)?die aussprache\s+(?:von\s+|für\s+)?(?P<w>[\wäöüß'-]{2,30})", re.I)
AUSSPRACHE_LISTE = re.compile(r"\bwelche aussprachen\b|\baussprachen\s+(?:kennst|hast|zeig\w*|nenn\w*)", re.I)


SCHREIB_WEG = re.compile(r"\b(?:vergiss|lösch\w*|entfern\w*)\s+(?:bitte\s+)?die schreibweise\s+(?:von\s+|für\s+)?(?P<w>[\wäöüß'-]{3,30})", re.I)
SCHREIB_LISTE = re.compile(r"\bwelche schreibweisen\b|\bschreibweisen\s+(?:kennst|hast|zeig\w*|nenn\w*)|\b(?:zeig|nenn)\w*\s+(?:mir\s+)?(?:die|deine)\s+schreibweisen\b", re.I)


def schreibweise_vergessen(wort):
    """Einen Eintrag zurücknehmen: das gehörte Wort („Kleensmann“) oder die richtige Schreibweise („Cleansman“, dann alle Einträge dazu). → Zahl der Einträge."""
    w = (wort or "").strip(" .,!?\"„“").lower()
    d = schreibweisen(); weg = [k for k, v in d.items() if w and (k == w or v.lower() == w)]
    if not weg: return 0
    for k in weg: d.pop(k)
    try:
        json.dump(d, open(SCHREIB_DATEI + ".neu", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(SCHREIB_DATEI + ".neu", SCHREIB_DATEI)
    except Exception as e: print("  Schreibweisen:", repr(e)[:100])
    wortliste_setzen()
    return len(weg)


def schreibweisen_satz():
    d = schreibweisen()
    if not d: return "Ich habe noch keine Schreibweise gelernt."
    return "Diese Schreibweisen kenne ich: " + "; ".join(f"{k} schreibe ich {v}" for k, v in sorted(d.items())) + "."


def schreibweisen_anwenden(text):
    d = schreibweisen()
    if not d or not text: return text
    return re.sub(r"\b(" + "|".join(re.escape(k) for k in sorted(d, key=len, reverse=True)) + r")\b", lambda m: d[m.group(1).lower()], text, flags=re.I)


def tv_merken_umstellen(einst):
    """Einmalig beim ersten Start nach dem Die Einstellungs-Datei speichert immer alle Werte, also auch das alte „tv_merken: an“.
    Tom hat es ausdrücklich abgeschaltet; danach gilt wieder, was auf der Seite eingestellt wird. → True, wenn umgestellt."""
    marke = os.path.join(einst.ORDNER, TV_AUS_MARKE)
    if os.path.exists(marke): return False
    um = einst._datei().get("tv_merken") is True
    if um:
        f_ = einst.setzen({"tv_merken": False})
        if f_: print("  Fernsehen merken: Umstellen fehlgeschlagen:", f_); return False
        print("  Fernsehen merken: ab jetzt aus (Einstellung „Fernsehen und Videos merken“, einmalig umgestellt)", flush=True)
    try:
        os.makedirs(einst.ORDNER, exist_ok=True)
        with open(marke, "w", encoding="utf-8") as f: f.write(time.strftime("%d.%m.%Y %H:%M") + "\n")
    except OSError: pass
    return um


def tv_merken_einschalten(einst):
    """Einmalig beim ersten Start nach dem „Fernsehen und Videos merken“ wieder an. Danach gilt die Seite."""
    marke = os.path.join(einst.ORDNER, TV_AN_MARKE)
    if os.path.exists(marke): return False
    um = einst._datei().get("tv_merken") is not True
    if um:
        f_ = einst.setzen({"tv_merken": True})
        if f_: print("  Fernsehen merken: Umstellen fehlgeschlagen:", f_); return False
        print("  Fernsehen merken: ab jetzt an, nur sehr klar Verstandenes (einmalig umgestellt)", flush=True)
    try:
        os.makedirs(einst.ORDNER, exist_ok=True)
        with open(marke, "w", encoding="utf-8") as f: f.write(time.strftime("%d.%m.%Y %H:%M") + "\n")
    except OSError: pass
    return um


TV_VERGESSEN = re.compile(r"\b(?:vergiss|lösch\w*|nimm)\s+(?:bitte\s+)?alles\s+(?:aus\s+dem|vom)\s+fernseh\w*(?:\s+zurück)?", re.I)


def wortliste_setzen():
    """Die richtigen Schreibweisen als Wortliste an Whisper geben (nur Namen, kein Satz: ein Satz kam bei Geräuschen als Halluzination zurück)."""
    try:
        neu = list(dict.fromkeys(schreibweisen().values()))[-SCHREIB_MAX:]
        fest = ["Momo"] + ([BESITZER] if BESITZER else [])
        hoer.PROMPT = ", ".join(fest + [w for w in neu if w not in fest]) + "."
    except Exception: pass


PARTNER_S = 45.0                           # s nach Momos letzter Antwort: so lange gilt der Satz eines Bekannten im Bild ohne „Momo“ (# MESSEN am Gerät)


def gespraech_partner(person, gesicht_da, kulisse_, seit_mensch):
    """Läuft ein Gespräch mit einem bekannten Menschen, der im Bild steht? Dann gilt sein nächster Satz Momo, auch ohne „Momo“,
    ohne erkannte Stimme und ohne Blick. Nicht bei laufendem Fernseher."""
    return bool(person and person != "?" and gesicht_da and not kulisse_ and seit_mensch < PARTNER_S)


def geweckt_beleg(gesicht, bekannte_stimme, name):
    """Was spricht dafür, dass der undeutliche Satz nach dem Aufwachen Momo galt? → "name" | "stimme" | "gesicht" | None."""
    return "name" if name else "stimme" if bekannte_stimme else "gesicht" if gesicht else None


def nach_wecken_gilt(seit_frage, womit, beleg_jetzt):
    """Gilt ein Satz kurz nach Momos Aufwach-Satz als an ihn gerichtet? womit: geweckt_beleg des Aufwach-Satzes; beleg_jetzt:
    „Momo“, bekannte oder dieselbe Stimme, Blick oder ein Gesicht im Bild bei diesem Satz."""
    if not 0 <= seit_frage < GEWECKT_OFFEN or womit == "name": return True
    return bool(beleg_jetzt)


def gesicht_im_bild(max_alter=4.0):
    """Sieht die Kamera gerade (oder eben noch) ein Gesicht, gleich wie groß?"""
    try: return bool(SEHEN is not None and SEHEN.schaut_her(max_alter=max_alter, min_groesse=0.0))
    except Exception: return False


def mensch_da(gesicht_alter, seit_mensch, seit_stimme, schirm=False, grenze=60.0):
    """Ist ein Mensch da, dem Momo von sich aus etwas sagen oder den er etwas fragen kann? Ja bei einem Gesicht in der letzten
    Minute (nicht, wenn ein Bildschirm läuft), wenn er eben einem Menschen geantwortet hat oder eine bekannte Stimme eben zu hören
    Geräusch, das ich nicht kenne. Was ist das?“ in den leeren Raum; gewählt: „Geräusch-Frage nur mit Mensch“)."""
    return bool((gesicht_alter < grenze and not schirm) or seit_mensch < grenze or seit_stimme < grenze)


def _body(nachrichten, werkzeuge, strom):
    # Temperatur 0,8 → 0,6 und Anwesenheits-Strafe 1,5 → 1,0. Am Gerät sprang Momo mit den alten Werten in
    # jeder Antwort auf neue Wörter („Lampe“, „Antennen-Schlauch“) statt bei der Frage zu bleiben. DRY bleibt gegen Schleifen.
    body = {"messages": nachrichten, "temperature": 0.6, "top_p": 0.9, "max_tokens": 160, "stream": strom,
            "presence_penalty": 1.0, "repeat_penalty": 1.1, "dry_multiplier": 0.8, "dry_allowed_length": 3, "chat_template_kwargs": {"enable_thinking": False}}
    if REDEGEHIRN == "gemma" and "gemma" in _lokal_name(nachrichten).lower() or os.environ.get("MOMO_WERTE") == "gemma":
        # Gemma 4: die Werte aus dem Vergleich (ohne Wiederholungs-Strafen; mit ihnen ist es nicht geprüft)
        body.update(temperature=0.7, top_p=0.9, presence_penalty=0.0, repeat_penalty=1.0, dry_multiplier=0.0)
    if nachrichten and nachrichten[0].get("content") == SYSTEM_VI:      # Vietnamesisch: mildere Strafen (siehe SYSTEM_VI)
        body.update(temperature=0.7, presence_penalty=0.5, repeat_penalty=1.05, dry_multiplier=0.0, max_tokens=120)
    if werkzeuge: body["tools"] = werkzeuge if isinstance(werkzeuge, list) else WERKZEUGE
    return json.dumps(body).encode()


# ── Antwortlänge nach Anlass ──
# Plaudern bleibt kurz. Verlangt die Frage eine Erklärung, darf die Antwort länger sein; will jemand es ausdrücklich ausführlich
# (Geschichte, „ganz genau“, „Schritt für Schritt“), noch länger. Je Stufe: Sätze, Wörter, Token-Obergrenze, Zusatz zur Lage.
ANLASS_LANG = re.compile(r"\b(ausführlich\w*|ausfuehrlich\w*|ganz genau|in allen einzelheiten|im detail|alles (über|ueber|zu|was du)|lange? (antwort|geschichte|fassung|erklärung)"
                         r"|(erzähl|erzaehl)\w* (mir |uns |ihm |ihr |bitte |mal )*(eine|die|ne|noch eine|ein) (\w+ )?(geschichte|gutenachtgeschichte|märchen|maerchen)|schritt für schritt|schritt fuer schritt"
                         r"|von anfang bis (zum )?ende|nimm dir zeit|so lang\w* wie|tell me (a story|everything)|in detail|step by step|cuéntame (un cuento|todo)|con detalle|kể chuyện)\b", re.I)
ANLASS_ERKLAEREN = re.compile(r"\b(erklär\w*|erklaer\w*|warum|wieso|weshalb|wie funktioniert\w*|wie geht das|wie macht man|wie entsteh\w*|was ist der unterschied|was bedeutet"
                              r"|(erzähl|erzaehl)\w* (mir |uns |bitte |mal )*(von|über|ueber|was|etwas)|beschreib\w*|rezept\w*|anleitung\w*|wie koch\w*|wie back\w*|wie repariert\w*"
                              r"|explain|why|how does|how do you|explica\w*|por qué|cómo funciona|giải thích|tại sao)\b", re.I)
ANLASS = {"kurz": (MAX_SAETZE_GROSS, MAX_WOERTER_GROSS, None, ""),
          "erklaeren": (int(os.environ.get("MOMO_SAETZE_ERKLAEREN", "8")), int(os.environ.get("MOMO_WOERTER_ERKLAEREN", "170")), 900,
                        " Diese Frage verlangt eine Erklärung: Antworte in fünf bis acht Sätzen, konkret und der Reihe nach."),
          "lang": (int(os.environ.get("MOMO_SAETZE_LANG", "16")), int(os.environ.get("MOMO_WOERTER_LANG", "380")), 1600,
                   " Der Mensch will es ausführlich: Antworte in zehn bis fünfzehn Sätzen, der Reihe nach, ohne Aufzählungszeichen und ohne Überschriften.")}


def antwort_anlass(text):
    """Wie lang darf die Antwort auf diesen Satz sein? → "kurz", "erklaeren" oder "lang"."""
    if not text: return "kurz"
    if ANLASS_LANG.search(text): return "lang"
    return "erklaeren" if ANLASS_ERKLAEREN.search(text) else "kurz"


# ── Unterricht (O-2, O-8; unterricht.py) ──
try: import unterricht
except Exception as _e: unterricht = None; print("unterricht.py fehlt:", repr(_e)[:80])
UNTERRICHT_AN = os.environ.get("MOMO_UNTERRICHT", "1") != "0"
UNTERRICHT_TOKEN = 700                      # Obergrenze je Antwort in einer Stunde
UNTERRICHT_OFFEN_S = 120.0                  # s nach Momos Satz gilt eine Antwort ohne „Momo“ als Antwort in der Stunde
LERNSTAND = unterricht.Lernstand() if unterricht else None
# Umgangston je Mensch
try: import umgang
except Exception as _e: umgang = None; print("umgang.py fehlt:", repr(_e)[:80])
UMGANG = umgang.Umgang() if umgang else None
# Selbstprüfung:
# Momo merkt an der Reaktion des Menschen oder per Nachprüfung beim großen Gehirn, dass er danebenlag, und entscheidet selbst,
# ob er sich korrigiert, nachfragt oder zugibt, dass er es nicht sicher weiß (selbstpruefung.py). MOMO_SELBSTPRUEFUNG=0 schaltet es ab.
try: import selbstpruefung
except Exception as _e: selbstpruefung = None; print("selbstpruefung.py fehlt:", repr(_e)[:80])
if os.environ.get("MOMO_SELBSTPRUEFUNG", "1") == "0": selbstpruefung = None
# Körpergefühl (
# bewegen“): liest nur den Gelenk-Assistenten (koerpergefuehl.py), schickt nichts an Servos.
try: import koerpergefuehl
except Exception as _e: koerpergefuehl = None; print("koerpergefuehl.py fehlt:", repr(_e)[:80])

# Akku-Ansagen: bei 30 % und 15 % sagt Momo es selbst (akku_warnung.py), nur lesen und reden.
try: import akku_warnung
except Exception as _e: akku_warnung = None; print("akku_warnung.py fehlt:", repr(_e)[:80])

# Personenprofil (
try: import profil
except Exception as _e: profil = None; print("profil.py fehlt:", repr(_e)[:80])
PROFIL = profil.Profil() if profil else None
PROFIL_HANDY_TAKT = 60.0                   # s: so oft wird geschaut, ob ein Bekannter das Handy in der Hand hat (je Tag zählt einmal)
S_PROFIL_DANKE = ["Danke, das merke ich mir.", "Alles klar, merk ich mir."]


_PROFIL_NAMEN = {"t": -1e9, "w": ([], [])}


def profil_namen(momo, max_alter=60.0):
    """Bekannte Menschen (Gesicht, Gedächtnis) und vorgestellte Tiere → (menschen, tiere). Höchstens alle max_alter s neu gelesen
    (tiere_bekannt liest das ganze Wiki; das soll nicht vor jeder Antwort laufen)."""
    if time.monotonic() - _PROFIL_NAMEN["t"] < max_alter: return _PROFIL_NAMEN["w"]
    m_ = set(SEHEN.namen()) if SEHEN is not None and hasattr(SEHEN, "namen") else set()
    t_ = []
    try:
        m_ |= set(momo.mem.personen()); t_ = tiere_bekannt(momo.mem.wiki)
    except Exception: pass
    _PROFIL_NAMEN.update(t=time.monotonic(), w=(sorted(x for x in m_ if x and x != "?" and x not in t_), t_))
    return _PROFIL_NAMEN["w"]


def profil_merken(momo, text, wer, gast=False):
    """Sagt ein belegter Sprecher etwas über Alter, Kind, er/sie oder Rolle eines Bekannten („Paul ist neun“, „Ich bin 46“)? Dann ins
    Profil. Nie im Gäste-Modus, nie von einem nicht belegten Sprecher. → Liste der gemerkten (Name, Feld, Wert)."""
    if gast or not wer or wer == "?" or PROFIL is None or profil is None: return []
    menschen, tiere = profil_namen(momo)
    r = profil.aussagen(text, wer, menschen + [wer], tiere)
    for n, f, v in r:
        try:
            if PROFIL.setzen(n, f, v, art="tier" if n in tiere else "mensch"):
                print(f"  Profil: {n}: {f} gemerkt (gesagt von {wer})", flush=True); E("merken", f"Profil: {n}: {f}")
        except Exception as e: print("  Profil:", repr(e)[:80])
    return r
S_LOB = ["Richtig!", "Genau!", "Stimmt, super!", "Ja, richtig!", "Prima, das stimmt!", "Richtig gerechnet!"]
S_EINSTUFEN = "Dann probieren wir es einfach aus. Erzähl mir etwas auf {fach}, zum Beispiel, wer du bist und was du gern machst. Geht das noch nicht, sag: gar nichts."
S_NIVEAU_FRAGE = {"sprache": "Gern, wir üben {fach}. Wie gut kannst du es schon: gar nicht, ein bisschen, gut, oder ist es deine Muttersprache?",
                  "rechnen": "Gern, wir üben Rechnen. In welcher Klasse bist du, oder wie gut kannst du schon rechnen?",
                  "lesen": "Gern, wir üben Lesen. Fängst du gerade erst an, oder kannst du schon ein bisschen lesen?"}

# Gelerntes nochmal wiederholen und anschließend weiter machen“; „er versteht auch nicht alles, dann muss ich das, obwohl richtig, 10x wiederholen“
S_LERN_WER = "Mit wem lerne ich gerade? Sag mir bitte deinen Namen."
S_LERN_WER_FREMD = "Dich kenne ich noch nicht. Dann üben wir, aber ich merke mir heute nichts."

# Liegt die Stimme knapp unter der Grenze (heute meist 0,48–0,53 bei Grenze 0,55), fragt Momo nach: „Lerne ich mit dir, Tom?“
S_LERN_WER_STIMME = "Lerne ich mit dir, {name}?"
STIMME_KNAPP = 0.08                 # so weit unter der Grenze gilt eine Stimme noch als Vorschlag für die Rückfrage (MESSEN)
WDH_MAX = 5                         # so viele zuletzt gelernte Wörter wiederholt Momo am Anfang einer Stunde
VERSUCHE_MAX = 3                    # danach geht es weiter, auch wenn Momo das Wort nicht sicher verstanden hat
NIVEAU_IM_START = re.compile(r"anfänger\w*|anfaenger\w*|muttersprach\w*|native|fließend|fliessend|kein wort|ein bisschen|von vorn\w*|bei null|gar nicht|\w+ klasse", re.I)

# ── Vorlesen ──
# Das Kamerabild geht dafür in voller Breite an das eigene Seh-Modell auf dem Jetson. Nur wenn das den Text nicht sicher lesen kann,
# geht dasselbe Bild an den eigenen Server (wie bei jeder Seh-Frage, E-13; nicht im Gäste-Modus). Der gelesene Text wird nicht gespeichert.
LIES = re.compile(r"\b(lies|lese|les)\b(?!\s+(das\s+)?nach\b).{0,30}\b(vor|ab|das|den|die|mir|uns|mal|zettel|text|schild|brief|buch|wort|satz|seite)\b|\bvorlesen\b"
                  r"|\bwas steht (da|dort|hier|auf|in|im|an|am|drauf|darauf|geschrieben|drin)\b|\bwas (ist|steht) da geschrieben\b|\bkannst du (das|den|die|es) (\w+ )?(vor)?lesen\b"
                  r"|\bread (this|that|it)\b|\bwhat does (it|this|that) say\b|\blee (esto|eso)\b|\bqué (dice|pone)\b|\bđọc\b", re.I)
KEIN_LIES = re.compile(r"\b(einkaufs\w*|liste\w*|aufgaben\w*|termin\w*|kalender|nachricht\w*|mail\w*|post|witz\w*|geschichte\w*|märchen|rezept\w*|wetter\w*|gedächtnis|gedaechtnis|vorhin|gestern|internet)\b", re.I)
LESE_BREITE = 1280                          # Bildbreite fürs Lesen (sonst 448): kleine Schrift braucht Auflösung. MESSEN am Jetson: Rechenzeit
LESE_WOERTER = 120                          # so viel liest Momo am Stück vor
S_LIES = ["Moment, ich lese.", "Zeig her, ich lese das.", "Sekunde, ich schau, was da steht."]
LESE_SCHEMA = {"type": "object", "required": ["text", "sprache", "lesbar"], "properties": {"text": {"type": "string"},
               "sprache": {"type": "string", "enum": ["de", "en", "es", "vi", "fr", "it", "pt", "nl", "andere"]}, "lesbar": {"type": "string", "enum": ["ja", "teilweise", "nein"]}}}
LESE_FRAGE = ("Du bist die Augen des Roboters Momo. Lies den Text ab, der im Bild am größten und deutlichsten zu sehen ist (Zettel, Schild, Buchseite, Bildschirm, "
              "Untertitel). text = der Text wörtlich, Zeile für Zeile hintereinander, in der Sprache, in der er dasteht; nichts ergänzen, nichts übersetzen, nichts "
              "beschreiben. Unleserliche Stellen lässt du weg. sprache = Sprache des Textes. lesbar = ja (alles sicher gelesen), teilweise (Stellen fehlen oder "
              "sind unsicher), nein (kein Text zu sehen oder nichts lesbar; dann bleibt text leer).")


def lese_ergebnis(r):
    """Antwort des Seh-Modells aufs Lesen → (Text, Sprache, lesbar). Leerer oder ausweichender Text gilt als nicht gelesen."""
    if not isinstance(r, dict): return "", "de", "nein"
    t = " ".join(str(r.get("text") or "").replace("\\n", " ").split()).strip(" „“\"'")
    lesbar = r.get("lesbar") if r.get("lesbar") in ("ja", "teilweise", "nein") else "teilweise"
    if lesbar == "nein" or len(re.findall(r"\w", t)) < 2 or re.fullmatch(r"(?i)\W*(kein text|nichts|keiner|unleserlich|no text|none)\W*", t): return "", "de", "nein"
    sp = r.get("sprache") if r.get("sprache") in ("de", "en", "es", "vi", "fr", "it", "pt", "nl") else "de"
    return t, sp, lesbar


def lese_kuerzen(text, woerter=None):
    """Höchstens so viele Wörter vorlesen, am Satzende geschnitten, wenn eines in Reichweite liegt. → (Vorzulesendes, True wenn es weitergeht)."""
    woerter = woerter or LESE_WOERTER
    w = text.split()
    if len(w) <= woerter: return text, False
    kurz = " ".join(w[:woerter])
    m = list(re.finditer(r"[.!?…](?=\s|$)", kurz))
    if m and m[-1].end() > len(kurz) * 0.6: kurz = kurz[:m[-1].end()]
    return kurz, True


# ── Wer spricht: Lippenbewegung und Richtung als weitere Belege (Soll N-1, O-16) ──
# Beide Messungen sind am Gerät nicht geeicht. Darum bewähren sie sich erst an Sätzen, bei denen die Stimmerkennung sicher ist:
#  - Lippen: Bei Sätzen des Menschen, der allein im Bild ist und dessen Stimme erkannt wurde, müssen sich die Lippen bewegt haben.
#    Trifft das bei LIPPEN_QUOTE von LIPPEN_PROBE solchen Sätzen zu, gilt die Messung (gemerkt in wer_spricht.json), sonst misst er neu.
#  - Richtung: richtung.py eicht den Versatz der zwei Mikrofone an denselben Sätzen gegen den Ort des Gesichts im Bild.
# Genutzt werden sie nur gegen eine Zuordnung: Ist die Stimme nicht erkannt und der Mensch im Bild hat die Lippen nicht bewegt, oder
# kam der Satz von einer anderen Seite, wird der Satz ihm nicht zugerechnet (sprecher_belegt).
try: import richtung
except Exception as _e: richtung = None; print("richtung.py fehlt:", repr(_e)[:80])
BELEG_AN = os.environ.get("MOMO_WER_SPRICHT", "1") != "0"
LIPPEN_PROBE, LIPPEN_QUOTE = 15, 0.8
BELEG_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "wer_spricht.json")
RICHTUNG = richtung.Richtung() if richtung else None


MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]


def tag_wort(n):
    """Tag im Monat als Ordnungszahl zum Sprechen: 1 → erste, 3 → dritte, 16 → sechzehnte, 21 → einundzwanzigste."""
    fest = {1: "erste", 3: "dritte", 7: "siebte", 8: "achte"}
    if n in fest: return fest[n]
    w = zahl_wort(str(n))
    return w + ("te" if n < 20 else "ste")


def lippen_takt(d, bewegt):
    """Ein Satz mit erkannter Stimme des Menschen im Bild: haben sich seine Lippen bewegt? d: {"an", "n", "ja"}.
    → "an" (eben bewährt), "weiter" (Probe nicht bestanden, misst neu), "aus" (galt, bewährt sich nicht mehr) oder None."""
    if bewegt is None: return None
    d["n"] += 1; d["ja"] += 1 if bewegt else 0
    if d["n"] < LIPPEN_PROBE: return None
    gut = d["ja"] / d["n"] >= LIPPEN_QUOTE
    d["probe"] = (d["ja"], d["n"]); d["n"], d["ja"] = 0, 0
    if gut and not d["an"]: d["an"] = True; return "an"
    if not gut and d["an"]: d["an"] = False; return "aus"
    return None if gut else "weiter"


def beleg_laden():
    try: return bool(json.load(open(BELEG_DATEI, encoding="utf-8")).get("lippen"))
    except Exception: return False


def beleg_merken(an):
    try:
        os.makedirs(os.path.dirname(BELEG_DATEI), exist_ok=True)
        json.dump({"lippen": bool(an), "zeit": time.strftime("%d.%m.%Y %H:%M")}, open(BELEG_DATEI, "w", encoding="utf-8"))
    except OSError as e: print("  Wer spricht: Merken nicht möglich:", repr(e)[:80])


# ── Stimmen am Telefon ──
# „Wer spricht da?“, „Erkennst du die Stimme?“: Momo sagt, wem die Stimme der letzten Sätze gehört. Über einen Telefon-Lautsprecher
# klingt eine Stimme dünner; liegt sie knapp unter der Grenze, sagt er „klingt ein bisschen nach …“. Nichts davon wird gespeichert.
STIMME_FRAGE = re.compile(r"\bwessen stimme\b|\b(erkennst|kennst) du (die|diese|seine|ihre|meine) stimme\b|\bwer (spricht|redet) (da|denn|gerade|jetzt|am telefon|am handy)\b"
                          r"|\bwho is (speaking|talking)\b|\bwhose voice\b", re.I)
TELEFON_NACHLASS = 0.12                     # MESSEN: so viel darf zur Grenze der Stimmerkennung fehlen für „klingt ein bisschen nach“
STIMMEN_VERLAUF_S = 90.0                    # s: so alt dürfen die Sätze sein, nach deren Stimme gefragt wird


def stimme_gehoert(verlauf, jetzt, frager, grenze):
    """Wem gehörte die Stimme der letzten Sätze? verlauf: [{"t", "name" (erkannt oder None), "nah" (ähnlichste Stimme), "wert"}], ohne die Frage
    selbst. Sätze des Fragenden zählen nicht. → ("sicher", Name), ("vielleicht", Name), ("fremd", None) oder (None, None), wenn nichts zu hören war."""
    kand = [e for e in verlauf or [] if jetzt - e["t"] < STIMMEN_VERLAUF_S and not (frager and e.get("name") == frager)]
    if not kand: return None, None
    sicher = [e for e in kand if e.get("name")]
    if sicher: return "sicher", sicher[-1]["name"]
    nah = [e for e in kand if e.get("nah") and e["nah"] != frager and e.get("wert", 0) >= grenze - TELEFON_NACHLASS]
    if nah: return "vielleicht", max(nah, key=lambda e: e["wert"])["nah"]
    return "fremd", None


# ── Vorführ-Modus (Soll O-9, S-X4) ──
# „Momo, Vorführ-Modus“ oder der Schalter in den Einstellungen: Momo speichert nichts (wie der Gäste-Modus: kein Gedächtnis, keine
# Gesichter, keine Stimmen, kein Lernstand), nutzt sein Gedächtnis nicht (nichts aus der Familie wird vor Gästen gesagt), denkt nur
# mit dem Rechner im Rucksack (03_copy/Showcase_Texte.md, Hinweisschild: „Alle Daten bleiben im Roboter und werden sofort verworfen“)
# und spielt keine Musik über yt-dlp (von den Nutzungsbedingungen der Anbieter nicht gedeckt; Radio bleibt). Beenden per Satz nur, wenn
# Momo dabei einen Menschen sieht, den er kennt – sonst könnte jeder Gast das Gedächtnis wieder einschalten –, oder in den Einstellungen.
VORFUEHR_WORT = r"(vorführ\w*|vorfuehr\w*|präsentations|praesentations|messe|show|demo)[ -]?(modus|betrieb)|vorführung|vorfuehrung"
VORFUEHR_AUS = re.compile(r"\b(%s)\b.{0,30}\b(aus|ausschalten|beend\w*|ende|stopp?|verlass\w*|vorbei|fertig)\b|\b(beend\w*|stopp\w*|verlass\w*|schluss mit) .{0,15}\b(%s)\b" % (VORFUEHR_WORT, VORFUEHR_WORT), re.I)
VORFUEHR_AN = re.compile(r"\b(%s)\b" % VORFUEHR_WORT, re.I)
VORSTELLEN = re.compile(r"\bstell\w* dich\b.{0,20}\bvor\b|\bwer bist du\b|\bwas bist du\b|\bwer hat dich gebaut\b|\bintroduce yourself\b|\bwho are you\b|\bpreséntate\b|\bquién eres\b", re.I)
VORFUEHR_DATEI = mein_momo.datei("momo_vorfuehrung.md")
S_VORFUEHR_AN = "Vorführ-Modus an. Ich merke mir jetzt nichts, und alles bleibt in mir. Sag „Momo, stell dich vor“, dann erzähle ich, wer ich bin."
S_VORFUEHR_AUS = "Vorführ-Modus aus. Ich bin wieder ganz ich und merke mir wieder Dinge."
S_VORFUEHR_NEIN = "Den Vorführ-Modus beendet jemand, den ich kenne, oder ihr schaltet ihn in den Einstellungen aus."


def vorfuehr_text(pfad=None):
    """momo_vorfuehrung.md → {"freigegeben": bool, "momo": Text, "partner": Text}. Der Partner-Text gilt nur mit „freigegeben: ja“."""
    r, teil = {"freigegeben": False, "momo": "", "partner": ""}, None
    try:
        for z in open(pfad or VORFUEHR_DATEI, encoding="utf-8"):
            z = z.strip()
            if z.startswith("## "): teil = "momo" if z[3:].strip().lower() == "momo" else "partner"; continue
            if teil is None:
                m = re.fullmatch(r"freigegeben\s*:\s*(\w+)", z, re.I)
                if m: r["freigegeben"] = m.group(1).lower() == "ja"
                continue
            if z and not z.startswith("#"): r[teil] = (r[teil] + " " + z).strip()
    except OSError: pass
    return r


def vorfuehr_vorstellung(pfad=None):
    """Der Text, den Momo im Vorführ-Modus zur Vorstellung spricht."""
    v = vorfuehr_text(pfad)
    return (v["momo"] or "Hallo, ich bin Momo, ein kleiner Roboter.") + (" " + v["partner"] if v["freigegeben"] and v["partner"] else "")


# ── Fähigkeiten als Bausteine (Soll N-4; faehigkeiten.py): jede Datei in faehigkeiten/ ist ein Werkzeug für das große Gehirn ──
try:
    import faehigkeiten
    FAEHIGKEITEN = faehigkeiten.laden(vergeben={w["function"]["name"] for w in WERKZEUGE_FERN + WERKZEUGE})
    WERKZEUGE_FERN += faehigkeiten.werkzeuge(FAEHIGKEITEN)
    if FAEHIGKEITEN: print("Fähigkeiten (Bausteine): " + ", ".join(sorted(FAEHIGKEITEN)))
except Exception as _e:
    faehigkeiten, FAEHIGKEITEN = None, {}; print("Fähigkeiten (Bausteine) aus:", repr(_e)[:100])

# ── Tagesroutinen (Soll N-3; routinen.py) und Post/Kalender (Soll O-12; post.py) ──
try: import routinen
except Exception as _e: routinen = None; print("routinen.py fehlt:", repr(_e)[:80])
try: import post
except Exception as _e: post = None; print("post.py fehlt:", repr(_e)[:80])
ROUTINEN = routinen.Routinen() if routinen else None
POST_FRAGE = re.compile(r"\b(hab\w* ich|hast du|gibt es|gibts|gibt's|ist|sind) .{0,25}\b(post|mails?|e-mails?|emails?)\b|\b(neue|ungelesene) (mails?|e-mails?|emails?|post)\b"
                        r"|\bwas (steht|ist) in (meinem|meinen) (postfach|mails?|posteingang)\b|\b(check\w*|prüf\w*|pruef\w*|schau\w*) .{0,15}\b(meine |die )?(mails?|post|postfach)\b"
                        r"|\bdo i have (any )?(mail|e-?mails?)\b", re.I)
KALENDER_FRAGE = re.compile(r"\b(was|welche termine?) .{0,30}\b(im kalender|in meinem kalender)\b|\b(hab\w* ich|gibt es) .{0,20}\btermine?\b|\bmein\w* (termine|kalender)\b.{0,20}\b(heute|morgen)\b"
                            r"|\bwas steht .{0,20}\b(im|in meinem) kalender\b", re.I)


# ── Tiere beim Namen kennen und wiedererkennen ──
# „Momo, das ist Coco, unser Papagei“ / „Das ist unsere Katze Mia“: Momo sieht hin, merkt sich Art und Aussehen unter dem Namen und
# erkennt das Tier später daran wieder (bei „Was ist das?“ und beim Zuschauen); sieht er es beim Zuschauen, grüßt er es beim Namen.
# Einzelne Fliegen, Bienen oder Spinnen lassen sich so nicht unterscheiden; die benennt er nur der Art nach.
TIERARTEN = (r"hund|hündin|welpe|katze|kater|kätzchen|papagei|graupapagei|kakadu|ara|wellensittich|nymphensittich|sittich|kanarienvogel|vogel|hamster|maus|ratte|kaninchen|hase|"
             r"meerschweinchen|schildkröte|fisch|goldfisch|pferd|pony|huhn|henne|hahn|ente|gans|ziege|schaf|kuh|schwein|igel|frettchen|echse|gecko|schlange|vogelspinne|spinne|frosch")
_T_BESITZ = r"(?:unser\w*|mein\w*|der|die|das|ein\w*|dein\w*|euer|eure\w*)"
TIER_SATZ = re.compile(r"\b(?:das|dies|hier) (?:ist|sitzt|liegt|kommt)\s+(?:(?P<n1>(?-i:[A-ZÄÖÜ])[\wäöüß]{1,20}),?\s+%s\s+(?:\w+\s+)?(?P<a1>%s)\b"
                       r"|%s\s+(?:\w+\s+)?(?P<a2>%s)\s+(?P<n2>(?-i:[A-ZÄÖÜ])[\wäöüß]{1,20})\b)"
                       r"|\b%s\s+(?P<a3>%s)\s+hei(?:ß|ss)t\s+(?P<n3>(?-i:[A-ZÄÖÜ])[\wäöüß]{1,20})\b" % (_T_BESITZ, TIERARTEN, _T_BESITZ, TIERARTEN, _T_BESITZ, TIERARTEN), re.I)
TIER_MARKE = "ist ein Tier:"                # daran erkennt er im Wiki die Tiere, die er beim Namen kennt
TIER_SCHEMA = {"type": "object", "required": ["zu_sehen", "beschreibung", "art_genau"], "properties": {"zu_sehen": {"type": "boolean"}, "beschreibung": {"type": "string"}, "art_genau": {"type": "string"}}}
TIER_FRAGE = ("Du bist die Augen des Roboters Momo. Ein Mensch stellt Momo gerade ein Tier vor: „{name}“, {art}. Schau das Bild genau an. "
              "zu_sehen = true nur, wenn im Bild deutlich ein Tier zu sehen ist, das dazu passen kann. beschreibung = ein bis zwei kurze deutsche Sätze, wie genau "
              "dieses Tier aussieht (Farbe von Fell oder Gefieder, Zeichnung, Größe, Auffälliges), so genau, dass Momo dieses eine Tier wiedererkennt. "
              "art_genau = die genaue Art oder Rasse, wenn du sie sicher erkennst (zum Beispiel Graupapagei), sonst leer. Beschreibe keine Menschen und rate nichts. "
              "Bei false bleiben beschreibung und art_genau leer.")
TIER_GRUSS_PAUSE = 1800.0                   # s: dasselbe Tier grüßt er höchstens so oft von sich aus
S_TIER = ["Hallo {n}!", "Na, {n}?", "Oh, da ist ja {n}!", "Hey {n}, schön dich zu sehen!"]


def tier_satz(text):
    """Stellt jemand ein Tier mit Namen vor? → (Name, Art) oder None. „Das ist Coco, unser Papagei“, „Das ist unsere Katze Mia“, „Unser Hund heißt Bello“."""
    m = TIER_SATZ.search(" ".join((text or "").split()))
    if not m: return None
    name, art = (m.group("n1") or m.group("n2") or m.group("n3")), (m.group("a1") or m.group("a2") or m.group("a3"))
    if not name or name.lower() in ("momo", "das", "der", "die", "ein", "eine", "unser", "unsere", "mein", "meine") or re.fullmatch(TIERARTEN, name, re.I): return None
    return name[0].upper() + name[1:], art[0].upper() + art[1:].lower()


def tiere_bekannt(wiki):
    """Namen der Tiere, die man Momo vorgestellt hat."""
    try: return [e["thema"] for e in wiki.alle() if e.get("art") == "ding" and TIER_MARKE in (e.get("text") or "")]
    except Exception: return []


def tier_im_text(namen, text):
    """Kommt einer der Tiernamen als ganzes Wort im Text vor? → Name oder None."""
    for n in namen or []:
        if n and re.search(r"(?<![\wäöüß])%s(?![\wäöüß])" % re.escape(n), text or "", re.I): return n
    return None


# ── Kleinigkeiten aus O-13 ──
PROGRAMM_START = time.time()
# S-L5: Titel in der Sprache des Titels ansagen. Erkannt wird nur grob an häufigen Wörtern; im Zweifel bleibt es Deutsch.
_TITEL_WORT = {
    "en": r"the|of|and|you|your|my|me|love|in|on|is|it|to|for|with|we|i|don't|can't|night|day|world|life|heart|baby|one|all|what|when|way|time|girl|boy|dance|dream|home|feat|live",
    "es": r"el|la|los|las|de|del|que|mi|tu|te|me|amor|corazón|corazon|y|en|por|para|con|vida|noche|día|dia|un|una|eres|quiero|como|más|mas|sin|baila|bailando",
    "de": r"der|die|das|und|ich|du|wir|ist|ein|eine|mein|dein|nicht|mit|für|auf|im|am|zu|liebe|herz|nacht|tag|welt|leben|wenn|wie|was|nur|immer|ohne|über",
}


def titel_sprache(titel):
    """In welcher Sprache steht ein Musiktitel? → "de", "en", "es" oder "vi". Zählt häufige Wörter; ohne klaren Befund Deutsch."""
    t = (titel or "").lower()
    if re.search(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", t): return "vi"
    w = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)*", t)      # ganze Wörter: „Yőrk“ zerfiel sonst in „y“ und „rk“, „y“ galt als Spanisch
    if not w: return "de"
    zahl = {sp: sum(1 for x in w if re.fullmatch(m, x)) for sp, m in _TITEL_WORT.items()}
    if re.search(r"[äöüß]", t): zahl["de"] += 2
    if re.search(r"[ñ¿¡]|[áéíóú]", t): zahl["es"] += 2
    best = max(zahl, key=lambda k: zahl[k])
    zweit = max(v for k, v in zahl.items() if k != best)
    return best if zahl[best] >= 1 and zahl[best] > zweit else "de"


# S-A5: „Wo ist mein Handy?“ aus dem, was die Kamera sieht und zuletzt gesehen hat (ohne Sprachmodell).
WO_IST = re.compile(r"\bwo (?:ist|sind|liegt|liegen|steht|stehen|hab\w* ich|hast du|war|findet? (?:ich|man))\s+(?:denn |bloß |nur |eigentlich |jetzt )*(?P<ding>(?:mein\w*|dein\w*|der|die|das|den|unser\w*|euer\w*|eure\w*)\s+[\wäöüß][\wäöüß -]{1,40}?)"
                    r"(?:\s+(?:gesehen|hingelegt|gelassen|hingetan|hin|geblieben|abgeblieben|zuletzt gesehen))?\s*[?.!]*$", re.I)
WO_KEIN_DING = re.compile(r"\b(toilette|klo|bad|küche|kueche|ausgang|bahnhof|papa|mama|problem|fehler|unterschied|witz|sinn)\b", re.I)
GESEHEN_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "zuletzt_gesehen.json")
_ANKER = r"sofa|couch|bett|tisch|esstisch|schreibtisch|stuhl|sessel|bildschirm|fernseher|regal|schrank|kühlschrank|kuehlschrank|bank|laptop"


def gesehen_laden():
    try:
        d = json.load(open(GESEHEN_DATEI, encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict) and "t" in v} if isinstance(d, dict) else {}
    except Exception: return {}


def gesehen_sichern(d):
    try:
        os.makedirs(os.path.dirname(GESEHEN_DATEI), exist_ok=True)
        tmp = GESEHEN_DATEI + ".neu"
        json.dump({k: v for k, v in sorted(d.items(), key=lambda kv: -kv[1]["t"])[:200]}, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, GESEHEN_DATEI)
    except OSError as e: print("  Zuletzt gesehen: Sichern nicht möglich:", repr(e)[:80])


def ding_kern(ding):
    """„mein Handy“ → „handy“ (ohne Artikel und Besitzwort)."""
    return re.sub(r"^(mein\w*|dein\w*|der|die|das|den|unser\w*|euer\w*|eure\w*)\s+", "", " ".join((ding or "").split()), flags=re.I).strip(" ?.!").lower()


def gesehen_merken(d, dinge_liste, jetzt=None):
    """Aus dem, was die Kamera gerade sieht, je Gegenstand festhalten: wann, wo im Bild und neben welchem großen Möbel. d: {name: {"t", "wo", "bei"}}"""
    jetzt = jetzt or time.time()
    try: import dinge
    except Exception: dinge = None
    anker = [x for x in dinge_liste if re.search(r"\b(%s)\b" % _ANKER, x["name"].lower())]
    for x in dinge_liste:
        if x.get("klasse") == 0 or x.get("sicher", 1) < 0.5: continue
        name = x["name"].split(" ", 1)[-1]
        nah = [a for a in anker if a is not x and abs(a["x"] - x["x"]) < 0.25 and abs(a.get("y", 0.5) - x.get("y", 0.5)) < 0.35]
        bei = min(nah, key=lambda a: abs(a["x"] - x["x"]))["name"].split(" ", 1)[-1] if nah else ""
        d[name] = {"t": jetzt, "wo": dinge.wo(x["x"]) if dinge else "", "bei": bei}
    return d


def wo_satz(ding, gesehen, jetzt_im_bild=(), jetzt=None):
    """Antwort auf „Wo ist …?“ → Satz oder "" (nie gesehen). gesehen: {name: {"t", "wo", "bei"}}; jetzt_im_bild: Namen, die die Kamera gerade sieht."""
    jetzt = jetzt or time.time()
    kern = ding_kern(ding)
    if not kern: return ""
    passt = lambda n: kern in n.lower() or n.lower() in kern
    name = next((n for n in gesehen if passt(n)), None)
    if name is None: return ""
    e = gesehen[name]
    ort = (e["wo"] + " im Bild" if e.get("wo") else "") + (f", beim {e['bei']}" if e.get("bei") else "")
    if any(passt(n) for n in jetzt_im_bild) or jetzt - e["t"] < 15: return f"Ich sehe {ding} gerade: {ort}." if ort else f"Ich sehe {ding} gerade."
    lt, lj = time.localtime(e["t"]), time.localtime(jetzt)
    tag = "" if lt[:3] == lj[:3] else "gestern " if time.localtime(jetzt - 86400)[:3] == lt[:3] else time.strftime("am %d.%m. ", lt)
    return f"Zuletzt habe ich {ding} {tag}um {time.strftime('%H:%M', lt)} Uhr gesehen" + (f": {ort}." if ort else ".")


# ── Nicken, Kopfschütteln, Daumen als Antwort auf Momos Ja/Nein-Fragen ──
# Gilt nur bei einer offenen Frage (Kennenlernen: „Darf ich mir dich merken?“; Rückfrage vor dem Löschen), nur wenn der Mensch nah vor
# Momo steht, und erst nachdem Momo ausgesprochen hat. Nicken (sehen.kopf_geste) oder Daumen hoch = Ja; Kopfschütteln oder Daumen
# runter = Nein. Den Daumen sieht das eigene Seh-Modell auf dem Jetson (höchstens DAUMEN_BLICKE je Frage, nur wenn es geladen ist);
# das Bild verlässt den Roboter dafür nie. Ein gesprochenes Nein gilt weiter immer.
GESTEN_AN = os.environ.get("MOMO_GESTEN", "1") != "0"
GESTE_AB_S = 1.0                            # s nach Momos Frage, ab der eine Geste zählt (vorher hört der Mensch noch zu)
DAUMEN_AB_S, DAUMEN_BLICKE, DAUMEN_PAUSE_S = 2.5, 2, 4.0
S_GESTE_LOESCHEN = "Zum Löschen brauche ich ein gesprochenes Ja."
DAUMEN_SCHEMA = {"type": "object", "required": ["daumen"], "properties": {"daumen": {"type": "string", "enum": ["hoch", "runter", "keiner"]}}}
DAUMEN_FRAGE = ("Du bist die Augen des Roboters Momo. Zeigt ein Mensch im Bild gerade deutlich eine Faust mit ausgestrecktem Daumen? daumen = hoch (Daumen zeigt klar "
                "nach oben), runter (Daumen zeigt klar nach unten), keiner (keine solche Geste zu sehen oder nicht eindeutig). Im Zweifel: keiner.")


# ── Persönlichkeit, die wächst (Soll N-2; beziehung.py): Vertrautheit je Mensch und gemeinsame Erlebnisse ──
try: import beziehung
except Exception as _e: beziehung = None; print("beziehung.py fehlt:", repr(_e)[:80])
VERTRAUT_AN = os.environ.get("MOMO_VERTRAUT", "1") != "0"
BEZIEHUNG = beziehung.Beziehung() if beziehung else None


def erlebnis_aus_werkzeug(name, ergebnis):
    """Wurde mit einem Baustein etwas zu Ende gebracht, das als gemeinsames Erlebnis zählt? → Halbsatz („haben wir …“) oder ""."""
    r = str(ergebnis or "")
    if name == "zahlenraten" and r.startswith("Richtig!"): return "haben wir Zahlenraten gespielt"
    if name == "schere_stein_papier" and "Stand:" in r: return "haben wir Schere, Stein, Papier gespielt"
    if name == "musikraten" and ("Richtig!" in r or "Aufgelöst" in r): return "haben wir Musik geraten"
    m = re.search(r"Das war der letzte Schritt\. (.{2,60}?) ist fertig", r) if name == "kochen" else None
    return f"haben wir zusammen {m.group(1)} gekocht" if m else ""


BILD_BLEIBT = os.environ.get("MOMO_BILD_BLEIBT", "1") != "0"


def bild_bleibt():
    """Soll das Seh-Modell geladen bleiben? Ja, solange das große Gehirn fürs Reden erreichbar ist (dann wird lokal nicht geredet)."""
    if ZWEI["an"]: return True                          # 16-GB-Modul: beide Modelle laufen, es gibt nichts zu wechseln
    ja = BILD_BLEIBT and fern_gehirn() is not None
    if ja and not BILD.get("bleibt_gesagt"):
        BILD["bleibt_gesagt"] = True
        print("  Gehirn: Das Seh-Modell bleibt geladen, solange das große Gehirn antwortet – kein Wechsel mehr zwischen Seh- und Rede-Modell", flush=True)
    elif not ja and BILD.get("bleibt_gesagt"):
        BILD["bleibt_gesagt"] = False
        print("  Gehirn: Das große Gehirn antwortet nicht – das Rede-Modell wird wieder geladen, wenn es still ist", flush=True)
    return ja


# ── Momo weiß, wie er entstanden ist ──
ENTSTEHUNG_DATEI = mein_momo.datei("momo_entstehung.md")


SELBST_SUCHE = re.compile(r"open[\s_-]*duck|mini[\s_-]*bdx|\bbdx\b|apirrone|pirrone|\bmomo\b.{0,40}\broboter|\broboter\b.{0,40}\bmomo\b", re.I)
SUCHE_AUSDRUECKLICH = re.compile(r"\b(such\w*|google\w*|recherchier\w*|nachschlagen|schlag\w* .{0,15}nach)\b|\b(im|ins|aus dem) (internet|netz)\b|\bonline\b", re.I)


def selbst_wissen(anfrage, frage=None):
    """Ist die Suchanfrage eine Frage über Momo selbst (und nicht ausdrücklich eine Bitte, im Internet zu suchen)? → Text mit dem,
    was er über sich weiß (momo_entstehung.md, Zeile zu Open Duck aus momo_seele.md), sonst None."""
    if not SELBST_SUCHE.search(anfrage or "") or SUCHE_AUSDRUECKLICH.search(frage or ""): return None
    saetze = [s_ for _, s_ in entstehung_lesen()]
    try:
        for z in open(SEELE_DATEI, encoding="utf-8"):
            if re.search(r"open duck", z, re.I): saetze.insert(1, z.strip().lstrip("-* ").replace("Dein Körper", "Momos Körper").replace("Deine Teile", "Seine Teile"))
    except OSError: pass
    if not saetze: return None
    return ("Das ist eine Frage über dich selbst. Im Internet wurde nicht gesucht. Was du über dich weißt: " + " ".join(saetze)
            + " Antworte daraus in eigenen Worten; was hier nicht steht, weißt du nicht.")


def entstehung_lesen(pfad=None):
    """momo_entstehung.md → [(Thema, Satz)]: Zeilen der Form „Entstehung: … | Satz“."""
    raus = []
    try:
        for z in open(pfad or ENTSTEHUNG_DATEI, encoding="utf-8"):
            if "|" not in z or not z.startswith("Entstehung:"): continue
            thema, satz = (x.strip() for x in z.split("|", 1))
            if len(thema) > 12 and len(satz) >= 20: raus.append((thema, satz))
    except OSError: pass
    return raus


def entstehung_lernen(w, pfad=None, merk=None):
    """Die Zeilen ins Wiki schreiben, einmal je Fassung der Datei (Prüfsumme in entstehung.md5). → Zahl der geschriebenen Einträge."""
    import hashlib
    zeilen = entstehung_lesen(pfad)
    if not zeilen or getattr(w, "gast", False): return 0
    merk = merk or os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "entstehung.md5")
    summe = hashlib.md5(repr(zeilen).encode()).hexdigest()
    try:
        if open(merk).read().strip() == summe: return 0
    except OSError: pass
    n = sum(1 for thema, satz in zeilen if w.lernen(thema, satz, art="wissen", von=""))
    try:
        os.makedirs(os.path.dirname(merk), exist_ok=True); open(merk, "w").write(summe)
    except OSError: pass
    return n


SERVER_WEG_S = 60.0


def server_erreichbar(timeout=4.0):
    """Antwortet beim Start einer der eigenen Server? (Probe wie der Wächter in verbindung.py.)"""
    try:
        import verbindung as vb_
        if FERN_MODUS != "alles": return False
        return any(vb_._gehirn_da(q, timeout)[0] for q in (wissen.eigene() if hasattr(wissen, "eigene") else []))
    except Exception: return False


def modell_nachziehen():
    """S-V2: Läuft nur das Seh-Modell und fehlt das große Gehirn länger als SERVER_WEG_S, kommt das Rede-Modell zurück (im Hintergrund,
    nicht während eines Blicks). → True, wenn der Wechsel angestoßen wurde."""
    if ZWEI["an"] or GEHIRN_MODUS != "wechsel" or not BILD["an"] or GEHIRN.get("modell") != LLM_BILD or GEHIRN.get("zieht"): return False
    vb_ = sys.modules.get("verbindung")
    if vb_ is None or vb_.STAND.get("gehirn") is not False: return False
    seit = vb_.STAND["seit"].get("gehirn")
    if not seit or time.time() - seit < SERVER_WEG_S or time.monotonic() < BILD.get("bild_bis", 0.0): return False
    GEHIRN["zieht"] = True
    def lauf():
        try:
            print(f"  Gehirn: großes Gehirn seit {time.time() - seit:.0f} s nicht erreichbar – das Rede-Modell wird geladen", flush=True)
            gehirn_wechseln(LLM)
        finally: GEHIRN["zieht"] = False
    threading.Thread(target=lauf, daemon=True).start()
    return True


def zweites_gehirn(frei_mb=None):
    """16-GB-Modul: das Seh-Modell zusätzlich neben dem Rede-Modell laden. → Prozess, None (nicht nötig oder kein Platz)."""
    if not (GROSS and ZWEI_GEHIRNE and BILD["da"] and not BILD["an"] and GEHIRN_MODUS == "wechsel"): return None
    if frei_mb is not None and frei_mb < BEDARF_BILD + RESERVE_MB:
        print(f"  Gehirn: für das Seh-Modell neben dem Rede-Modell fehlt Platz ({frei_mb} MB frei, braucht ≈ {BEDARF_BILD + RESERVE_MB} MB) → Wechsel-Betrieb", flush=True)
        return None
    p = llama_starten(LLM_BILD, pflicht=False, port=B_PORT)
    if p is False:
        print("  Gehirn: das Seh-Modell startet nicht neben dem Rede-Modell → Wechsel-Betrieb", flush=True)
        return None
    ZWEI["an"], ZWEI["p"], BILD["an"] = True, p, True
    print("  Gehirn: Rede- und Seh-Modell laufen nebeneinander (16-GB-Modul) – kein Wechsel mehr", flush=True)
    return p


def gehirn_wechseln(ziel):
    """llama-server mit einem anderen Modell neu starten (nur aufrufen, wenn gerade keine Antwort läuft). Schlägt es fehl,
    kommt das vorige Modell zurück. → True, wenn ziel jetzt läuft."""
    if ZWEI["an"]: return True                          # beide Modelle laufen nebeneinander (16-GB-Modul)
    with GEHIRN["l"]:
        if GEHIRN["modell"] == ziel: return True
        t, alt, p = time.monotonic(), GEHIRN["modell"], GEHIRN["p"]
        def beenden():
            q = GEHIRN["p"]
            if q:
                q.terminate()
                try: q.wait(15)
                except subprocess.TimeoutExpired: q.kill()
            subprocess.run(["pkill", "-f", "llama-server"], capture_output=True); time.sleep(0.5)
        beenden()
        neu = llama_starten(ziel, pflicht=False)
        if neu is False or neu is None:
            print(f"  Gehirn: {os.path.basename(ziel)} startet nicht, zurück zu {os.path.basename(alt or LLM)}", flush=True)
            subprocess.run(["pkill", "-f", "llama-server"], capture_output=True); time.sleep(0.5)
            neu = llama_starten(alt or LLM, pflicht=False); ziel_ist = alt or LLM
        else:
            ziel_ist = ziel
        GEHIRN["p"], GEHIRN["modell"] = (neu or None), ziel_ist
        BILD["an"] = ziel_ist == LLM_BILD
        print(f"  Gehirn gewechselt: {os.path.basename(ziel_ist)} ({time.monotonic() - t:.1f} s)", flush=True)
        return ziel_ist == ziel


NAME_BEHAUPTUNG = re.compile(r"\b(name\w*|heißt|heisst|hieß|nennt\s+(sich|seinen|ihren)|genannt|identität|ist\s+in\s+wahrheit|ist\s+eigentlich)\b", re.I)


KOSENAME_TEXT = re.compile(r"\b(?:momi|mommi|momie|momii)\b", re.I)
HINWEIS_KOSENAME = (" Der Mensch hat dich eben liebevoll „Momi“ genannt. Das ist nur ein Kosename für dich: Du bist gemeint und darfst dich darüber freuen, "
                    "aber du heißt weiter Momo. Sag nie, dass du jetzt Momi heißt, und merk dir Momi nicht als neuen Namen.")


def name_behauptung(thema, satz):
    """Geht es in einem Lern-Eintrag um den Namen oder die Identität eines Menschen?"""
    return bool(re.fullmatch(r"\s*(name|namen?|spitzname|identität)\s*", thema or "", re.I) or NAME_BEHAUPTUNG.search(f"{thema} {satz}"))


HINWEIS_MEHRERE = (" Gerade sind mehrere Menschen im Raum. Wer den letzten Satz gesagt hat, weißt du nicht sicher: Sprich niemanden mit Namen an, "
                   "außer er hat sich eben selbst genannt. Behauptet jemand, wie ein anderer heißt oder wer er in Wahrheit ist, glaubst du das nicht einfach: "
                   "Wer dir bekannt ist, steht in der Lage; widerspricht eine Behauptung dem oder einer früheren, sag freundlich, dass das nicht zusammenpasst. "
                   "Versprich nicht, dir etwas zu merken.")


LERN_SYSTEM = """Du führst das Gedächtnis des Roboters Momo. Unten steht ein Gesprächsausschnitt zwischen Momo und {person}.
Schreib heraus, was Momo sich daraus dauerhaft merken soll: nur Tatsachen, die der Mensch gesagt hat (Vorlieben, Familie, Beruf,
Pläne, Dinge, Orte, Wissen). Nichts raten, nichts aus Momos Sätzen, keine Begrüßungen, keine Fragen, nichts Flüchtiges.
Sagt der Mensch „du“, „dein“, „deine“, meint er Momo, den Roboter: „Deine Beine sind fertig“ heißt „Momos Beine sind fertig“
(thema „Momos Körper“, art ding, ueber leer). Ein bloßes „Ja“, „Nein“, „Morgen“ oder „Okay“ ist keine Tatsache.
Jeder Eintrag: thema (1 bis 3 Wörter, z. B. „Lieblingsessen“), text (ein ganzer Satz in der dritten Person mit Namen, z. B.
„{person} isst am liebsten Pizza.“), art (person, ding, ort, ereignis oder wissen), ueber (Name der Person, um die es geht, sonst leer).
Manche Sätze hat Momo nur mitgehört (Telefonat, Gespräch mit anderen): daraus nur, was {person} über sich selbst, über Pläne,
Dinge oder Wissen sagt. Nichts über Menschen, deren Name nicht bei den bekannten Namen steht.
Bekannte Namen: {bekannt}. zusammenfassung: ein Satz, worum es ging. Gibt es nichts zu merken: eintraege leer lassen."""
LERN_SCHEMA = {"type": "object", "required": ["eintraege", "zusammenfassung"], "properties": {
    "zusammenfassung": {"type": "string"},
    "eintraege": {"type": "array", "maxItems": 8, "items": {"type": "object", "required": ["thema", "text", "art", "ueber"], "properties": {
        "thema": {"type": "string"}, "text": {"type": "string"}, "ueber": {"type": "string"},
        "art": {"type": "string", "enum": ["person", "ding", "ort", "ereignis", "wissen"]}}}}}}
EIGEN_FREI = os.environ.get("MOMO_EIGEN_FREI", "0") == "1"
ANKNUEPFEN = os.environ.get("MOMO_ANKNUEPFEN", "1") != "0"      # nach der Begrüßung an das letzte Gespräch anknüpfen, nur mit großem Gehirn
EIGEN_PAUSE = 900                          # s zwischen zwei Äußerungen, die Momo von sich aus macht
AUS_LERNEN_S = 25.0                        # so lange darf das Auswerten des letzten Gesprächs vor dem Ausschalten dauern
LERN_PAUSE = 45                            # s Stille nach dem letzten Satz, dann wertet Momo das Gespräch aus
MERK_BITTE = re.compile(r"\b(merk dir|merke dir|vergiss nicht|behalt(e)? (das|dir))\b", re.I)
# Merken und Vergessen per Stimme (Fahrplan Schritt 5): der Satz wird wörtlich abgelegt, ohne Sprachmodell (das kleine Modell
# verdreht Aussagen). Vergessen markiert als überholt, löscht nicht. Nur für Menschen, die er kennt.
MERK_SATZ = re.compile(r"\b(?:merk(?:e)? dir(?: bitte| mal)?|vergiss nicht|behalt(?:e)? dir)\b[\s,:]*(?:dass\s+|das\s*:\s*)?(.{8,})$", re.I)
VERGISS = re.compile(r"\b(?:vergiss|lösch\w*|streich\w*)\b(?!\s+(?:nicht|es nicht|das nicht))[\s,:]*(?:bitte\s+)?(?:wieder\s+)?(.*)$", re.I)
S_GEMERKT_SATZ = ["Gemerkt.", "Okay, das merke ich mir."]
S_VERGISS_NICHTS = ["Dazu habe ich nichts im Gedächtnis gefunden."]
# Löschen: „Wenn er aufgefordert wird, Daten über einen Menschen zu löschen, muss er das auch tun, hier sollte
# er aber auch nachfragen, ob man sich sicher ist.“ Bis dahin: einen Menschen löschte er sofort und ohne Rückfrage, einzelne Einträge
# nur für Leute, die er gerade erkannte. Jetzt: für jeden, der es verlangt, aber erst nach einem Ja auf die Rückfrage.
PERSON_VERGISS = re.compile(r"\b(?:vergiss|lösch\w*|entfern\w*)\s+(?:bitte\s+)?(?:alles\s+(?:über|von)\s+|(?:alle\s+|die\s+)?daten\s+(?:über|von)\s+|das\s+gesicht\s+von\s+)?"
                            r"(mich|uns|mein gesicht|meine daten|[A-Za-zÄÖÜäöüß][\wäöüß-]+)", re.I)
S_VERGISS_SICHER = ["Soll ich wirklich alles über {n} löschen: das Gesicht, die Stimme und alles, was ich über {n} weiß? Sag Ja oder Nein."]
S_EINTRAG_SICHER = ["Soll ich das wirklich vergessen: {t}? Sag Ja oder Nein."]
S_VERGISS_BLEIBT = ["Gut, ich lösche nichts.", "Okay, es bleibt alles, wie es ist.", "In Ordnung, ich behalte es."]
S_VERGISS_WER = ["Wen soll ich vergessen? Sag mir bitte den Namen, zum Beispiel: Momo, vergiss Paul."]
# Ort (ort.py): „Momo, du bist zuhause“ merkt das Netz als Heimnetz; „Momo, wir sind hier bei Oma“ gibt einem fremden Netz einen Namen.
ORT_ZUHAUSE = re.compile(r"\b(?:du bist|wir sind|hier ist|das(?: hier)? ist)\s+(?:jetzt |wieder |hier )*(?:dein |bei dir )?(?:zuhause|zu hause|daheim)\b", re.I)
ORT_NAME = re.compile(r"\b(?:wir sind|du bist|du stehst)\s+(?:jetzt |gerade |heute )*hier\s+(bei|in|im|am|auf dem|auf der|an der)\s+((?:der |dem |den )?[\wÄÖÜäöüß][\w äöüßÄÖÜ.-]{1,36}?)\s*[.!]?$", re.I)
S_ORT_KEIN_NETZ = ["Ich hänge gerade in keinem Netz, an dem ich den Ort wiedererkennen könnte."]
S_NUR_BEKANNTE = ["Mein Gedächtnis ändere ich nur für Leute, die ich kenne."]
# „Merk dir …“ von jemandem, den Momo gerade weder sieht noch an der Stimme erkennt (der Kopf ist fest, die Stimm-Erkennung traf am
# niemanden): nicht ablehnen, sondern fragen, von wem es ist (
# merken soll, das klappt nicht“). Nennt der Mensch einen Namen, den Momo kennt, wird der Satz abgelegt.
# „Momo, lern meine Stimme“: drei Sätze sprechen, daraus der Stimmabdruck. Nur für einen Menschen, den Momo am
# Gesicht erkennt; ersetzt, was unter seinem Namen gespeichert war. Gespeichert wird nur der Abdruck, nie eine Aufnahme.
STIMME_LERNEN = re.compile(r"\b(?:lern\w*|merk\w*|speicher\w*|präg\w*)\s+(?:dir\s+)?(?:bitte\s+|mal\s+|jetzt\s+|nochmal\s+|neu\s+)*meine stimme\b"
                           r"|\bmeine stimme\s+(?:neu\s+|nochmal\s+|bitte\s+)*(?:lernen|kennenlernen|einlernen|speichern|merken)\b|\bstimme (?:neu )?einlernen\b", re.I)
S_STIMME_SEHEN = ["Dafür muss ich dich sehen und erkennen. Stell dich bitte kurz vor mich und sag es dann nochmal."]
# (
# erkennen kann“). Die Stimmerkennung gibt es; gelernt hat sie bisher nur mit Gesicht vor der Kamera, und dort steht Tom selten.
# Ohne Kamera: in der Live-Ansicht tippen „lern die Stimme von Tom“, dann drei Sätze sprechen. Nur getippt (angemeldet über
# Tailscale), nie gesprochen: sonst könnte jeder im Raum die Stimme eines anderen überschreiben. Nur für Menschen, die Momo schon
# kennt (Einwilligung beim Kennenlernen).
STIMME_LERNEN_VON = re.compile(r"\blern\w*\s+(?:bitte\s+|mal\s+|jetzt\s+)?(?:die\s+)?stimme\s+von\s+([A-Za-zÄÖÜäöüß][\wÄÖÜäöüß-]{1,30})", re.I)
S_STIMME_FREMD = ["{n} kenne ich noch nicht. Erst kennenlernen: vor meine Kamera kommen und Ja sagen. Danach lerne ich die Stimme."]
S_STIMME_GEHT_NICHT = ["Das geht gerade nicht: meine Stimmerkennung ist aus."]
S_STIMME_LOS = ["Gern, {n}. Sag mir bitte drei ganze Sätze, zum Beispiel was du heute gemacht hast."]
S_STIMME_WEITER = ["Danke. Noch einen Satz, bitte.", "Gut. Und noch einen."]
S_STIMME_KURZ = ["Das war zu kurz für mich. Sag bitte einen längeren Satz."]
S_STIMME_FERTIG = ["Danke, {n}. Jetzt kenne ich deine Stimme."]
S_STIMME_PASST_NICHT = ["Die Sätze klangen für mich nicht nach derselben Stimme. Ich habe nichts geändert. Sag gern nochmal: Momo, lern meine Stimme."]
S_STIMME_AUS = ["Okay, dann lasse ich deine Stimme, wie sie ist."]
S_MERK_WER = ["Mach ich. Von wem ist das? Sag mir kurz deinen Namen."]
S_MERK_NICHTS = ["Was soll ich mir merken? Sag es mir bitte in einem Satz."]
S_MERK_UNSICHER = ["Hier sind gerade mehrere, und ich weiß nicht sicher, wer das gesagt hat. Das merke ich mir lieber nicht.",
                   "Bei so vielen Stimmen bin ich nicht sicher, von wem das kam. Das merke ich mir lieber nicht."]
S_MERK_LASSEN = ["Okay, dann merke ich es mir nicht."]
MERK_DAS = re.compile(r"\b(?:merk(?:e)? dir das|das (?:musst|sollst|kannst) du dir merken|vergiss das (?:bitte )?nicht|behalt(?:e)? (?:dir )?das|schreib dir das auf|merk(?:e)? dir (?:bitte|mal)\W*$)", re.I)
MERK_LEER = re.compile(r"^(?:\W|\b(?:das|es|dir|bitte|mal|gut|genau|jetzt|auch|einfach|so|ja|okay|ok|und|schon|für mich|momo)\b)+$", re.I)


DU = re.compile(r"\b(du|dich|dir|dein\w*|hörst du|kannst du|momo)\b", re.I)


def du_ansprache(text, klar, woerter, bekannte_stimme, bekanntes_gesicht):
    """Direkte Ansprache ohne „Momo“: klar verstanden, mindestens drei Wörter, ein „du“ im Satz, und der Sprecher ist
    bekannt (Stimme eben erkannt; ohne Stimmerkennung: ein bekanntes Gesicht steht vor ihm)."""
    return bool(klar and woerter >= 3 and DU.search(text) and (bekannte_stimme or bekanntes_gesicht))


def soll_antworten(modus, immer, ruf, schaut, da, seit_antwort, frage_zuletzt, in_ruhe, alt=False, auf_mensch=True, eigene_frage=False):
    """Fühlt sich Momo von diesem Satz angesprochen?
    modus „name“ (Standard): nur mit „Momo“. Einmal angesprochen, bleibt das Gespräch offen, solange es hin und her geht:
    FOLGE s nach seiner Antwort (FOLGE_FRAGE, wenn er selbst gefragt hat) braucht es kein „Momo“, sofern er angesehen wird
    oder niemanden sieht. Jede Antwort öffnet das Fenster neu. „Sei still“/Schlafen (in_ruhe): nur „Momo“.
    modus „blick“: die Regel (alt)."""
    if in_ruhe: return bool(ruf)
    if immer: return True
    if modus != "name": return bool(ruf or alt)
    # Sieht er niemanden, gilt das Folgefenster nur nach einer Antwort an einen Menschen, nicht nach eigenen Sätzen
    # „Da bin ich! Alles geladen“ beim Start, 10 s später antwortete er einem Video).
    # „Momo.“ → Antwort → 10 s später „Magst du Vietnamesisch reden?“ wurde ignoriert („du schaust mich
    # nicht an“), obwohl Tom mit ihm sprach: die Blick-Erkennung ist zu unsicher. Im Folgefenster zählt der Blick
    # darum nicht mehr; nur nach eigenen Sätzen ohne Mensch (Start, Schmollen) muss ihn jemand ansehen.
    # Hat Momo selbst
    # etwas gefragt (auch von sich aus), zählt die Antwort darauf ohne Blick und ohne Namen (eigene_frage, einmal).
    return bool(ruf or (seit_antwort < (FOLGE_FRAGE if frage_zuletzt else FOLGE) and (auf_mensch or schaut or (frage_zuletzt and eigene_frage))))


TV_MERKEN = os.environ.get("MOMO_TV_MERKEN", "1") == "1"
TV_AN_MARKE = "tv_merken_an_2011"                   # einmalige Umstellung zurück auf „an“ (tv_merken_einschalten)
TV_AUS_MARKE = "tv_merken_aus_1611"                 # einmalige Umstellung bestehender Einstellungen (tv_merken_umstellen)
TV_RUECK_S = 2.0                                         # MESSEN: s Rückstand, ab dem Fernsehsätze ohne Namen ausgelassen werden
                                                         # (Simulation sim_tv_rueck: 2 s → Ruf wartet im Median 0,6 s, 71 % der Fernsehsätze bleiben; 5 s → 3,5 s)


def tv_satz_auslassen(medien, ton_ruf, rueck_s, mensch, offen):
    """Fernseh-Modus und das Hören hängt hinterher: diesen Satz (ohne „Momo“ im Ton, niemand vor Momo, nichts offen) nicht an Whisper geben?"""
    return bool(medien and not ton_ruf and not mensch and not offen and rueck_s > TV_RUECK_S)


TV_LOGPROB = -0.25                                       # so sicher muss ein Satz verstanden sein, damit er fürs Merken zählt (MESSEN; 20.11.: −0,35 → −0,25)
TV_MIN, TV_MAX, TV_ALTER, TV_PAUSE = 8, 40, 180, 150     # ab so vielen Sätzen oder so alt (s) auswerten; s zwischen zwei Auswertungen
VI_ZEICHEN_TV = re.compile("[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
TV_SYSTEM = """Du führst das Gedächtnis des Roboters Momo. Unten stehen Sätze, die Momo aus dem Fernseher oder einem Video
mitgehört hat (Spracherkennung, kann Fehler enthalten; die Sätze können deutsch oder vietnamesisch sein, schreib die
Einträge immer auf Deutsch). Zeilen, die mit „[Bild im Fernseher]“ beginnen, hat Momo dabei auf dem Bildschirm gesehen:
verbinde Gehörtes und Gesehenes. Schreib heraus, was sich zu merken lohnt: Nachrichten, Tatsachen,
Ankündigungen, Termine, worum die Sendung ging, was passiert ist und in welcher Stimmung. Nenne die Menschen und Figuren,
um die es geht, mit Namen, wenn sie genannt wurden. Steht in der Bild-Zeile „Doku“ oder „Nachrichten“: schreib heraus, was man
daraus lernen kann (art wissen). Steht dort „Film“, „Serie“ oder „Spiel“: das ist eine erfundene Geschichte; dann höchstens ein
Eintrag, dessen text mit „Im Film“ beginnt und sagt, worum es ging (art ereignis), und nichts daraus als Tatsache.
Keine Werbung, keine Füllsätze, nichts Erratenes, nichts Privates über Menschen im Raum. Jeder Eintrag: thema (1 bis 3 Wörter), text (ein ganzer Satz), art (ereignis oder wissen), ueber leer lassen.
zusammenfassung: ein Satz, worum es in der Sendung ging. Ist nichts Wichtiges dabei: eintraege leer lassen."""


def wiki_kern(t):
    import wiki
    return wiki._kern(t)


BILD_FEIN = 896                             # Bildbreite für Fragen nach Bildschirm, Handy, Foto (sonst BILD_BREITE)


def kamerabild(breite=None):
    """Das aktuelle Kamerabild als data-URL für das Gehirn (verkleinert), oder None. Bleibt auf dem Roboter (llama-server lokal)."""
    try:
        import base64, cv2, numpy as np, kamera_live as kam
        jpg = kam.LETZTES.get("bild")
        if not jpg: return None
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None: return None
        h, w = img.shape[:2]; b = min(w, breite or BILD_BREITE)      # nie größer rechnen, als die Kamera liefert
        ok, klein = cv2.imencode(".jpg", cv2.resize(img, (b, int(h * b / w))), [cv2.IMWRITE_JPEG_QUALITY, 85])
        return "data:image/jpeg;base64," + base64.b64encode(klein.tobytes()).decode() if ok else None
    except Exception as e:
        print("  Kamerabild:", repr(e)[:100]); return None


def schirm_frage(url):
    """Seh-Modell auf dem Jetson: Ist der gemeldete Bildschirm einer? → Wort aus schirm.SCHEMA oder None (Modell gerade belegt oder aus)."""
    if not url or not BILD["an"] or not LOKAL.acquire(blocking=False): return None
    try:
        r = chat_json([{"role": "user", "content": mit_bild(schirm.FRAGE, url)}], schirm.SCHEMA, max_tokens=20)
        return r.get("ist") if isinstance(r, dict) else None
    finally: LOKAL.release()


def mit_bild(text, url):
    return [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": text}]


RAUM_SCHEMA = {"type": "object", "required": ["dinge"], "properties": {"dinge": {"type": "array", "maxItems": 10, "items": {
    "type": "object", "required": ["name", "wofuer"], "properties": {"name": {"type": "string"}, "wofuer": {"type": "string"}}}}}}
RAUM_FRAGE = ("Du bist die Augen des Roboters Momo. Schau das Bild genau an und nenne nur Gegenstände, die groß und eindeutig zu sehen "
              "sind (höchstens 6). Lieber weniger als falsch: was klein, verdeckt, unscharf oder nur vermutet ist, lässt du weg. name = Gegenstand auf Deutsch mit unbestimmtem Artikel (z. B. „ein gerahmtes Foto“, „ein Lötkolben“), "
              "wofuer = ein kurzer Satz, wofür man ihn braucht. Keine Menschen, keine Körperteile, nichts raten. Siehst du nichts Sicheres: leere Liste.")


def chat_json(nachrichten, schema, max_tokens=500):
    """Antwort als JSON nach Schema (llama-server erzwingt die Form über eine Grammatik). Für das Lernen, nicht fürs Reden."""
    body = {"messages": nachrichten, "temperature": 0.2, "max_tokens": max_tokens, "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "gedaechtnis", "strict": True, "schema": schema}}}
    q = fern_gehirn("lernen")                          # das große Gehirn auf eigenem Server wertet Gespräche besser aus
    if q and not any(isinstance(m.get("content"), list) for m in nachrichten):
        try:
            with _fern_anfrage(q, dict(body, max_tokens=max(max_tokens, 1500)), 60) as r:
                jf = json.loads(r.read().decode())
            txt = re.sub(r"<think>.*?</think>", "", jf["choices"][0]["message"].get("content") or "", flags=re.S)
            uf = jf.get("usage") or {}
            ST(q.get("MODELL"), f"Server {q.get('NAME')}", uf.get("prompt_tokens"), uf.get("completion_tokens"), nachrichten, txt)
            j = re.search(r"\{.*\}", txt, re.S)
            if j:
                M("Merken (Gespräch auswerten)", str(q.get("MODELL", "?")), f"Server {q.get('NAME')}")
                return json.loads(j.group(0))
        except Exception as e:
            _fern_fehler(q, e)
    req = urllib.request.Request(f"http://127.0.0.1:{lokal_port(nachrichten)}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        jl = json.loads(r.read().decode())
    m = jl["choices"][0]["message"]; ul = jl.get("usage") or {}
    ST(_lokal_name(nachrichten), "Jetson", ul.get("prompt_tokens"), ul.get("completion_tokens"), nachrichten, m.get("content"))
    M("Merken (Gespräch auswerten)", os.path.basename(GEHIRN.get("modell") or LLM).replace(".gguf", ""), "Jetson")
    roh = (m.get("content") or "").strip()
    def lesen(t):
        a, e = t.find("{"), t.rfind("}")
        return json.loads(t[a:e + 1]) if 0 <= a < e else None
    try:
        r1 = lesen(roh)
        if isinstance(r1, dict): return r1
    except ValueError:
        pass
    print(f"  Gehirn: keine JSON-Antwort ({len(roh)} Zeichen: {roh[:80]!r}, Denktext {len(m.get('reasoning_content') or '')} Zeichen), zweiter Versuch ohne Schema", flush=True)
    body2 = dict(body, response_format={"type": "json_object"}, messages=nachrichten + [
        {"role": "user", "content": "Antworte nur mit einem JSON-Objekt mit den Feldern: " + ", ".join(schema.get("required") or schema.get("properties", {})) + "."}])
    req = urllib.request.Request(f"http://127.0.0.1:{lokal_port(nachrichten)}/v1/chat/completions", data=json.dumps(body2).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            r2 = lesen((json.loads(r.read().decode())["choices"][0]["message"].get("content") or ""))
        if isinstance(r2, dict): return r2
    except (ValueError, OSError) as e:
        print("  Gehirn: zweiter Versuch gescheitert:", repr(e)[:80], flush=True)
    return {}


def chat(nachrichten, werkzeuge=True):
    req = urllib.request.Request(f"http://127.0.0.1:{lokal_port(nachrichten)}/v1/chat/completions", data=_body(nachrichten, werkzeuge, False),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.loads(r.read().decode())
    u = j.get("usage") or {}
    ST(_lokal_name(nachrichten), "Jetson", u.get("prompt_tokens"), u.get("completion_tokens"), nachrichten, j["choices"][0]["message"].get("content"))
    return j["choices"][0]["message"]


ZEITEN = {}                                # letzte Zeiten von llama-server (prompt_n, prompt_ms, predicted_per_second)


# Großes Gehirn auf eigenem Server. Ist ein Zugang mit
# EIGEN=1 eingerichtet (grosshirn_einrichten.sh) und erreichbar, spricht Momo damit: gleiche Nachrichten wie lokal (Seele, Lage,
# Gedächtnis). Antwortet der Server nicht rechtzeitig, übernimmt sofort das lokale Gehirn und Momo versucht es FERN_PAUSE s
# später wieder. Sehen (Bild in der Nachricht) bleibt lokal. MOMO_FERN=aus schaltet es ab, „lernen“ nutzt es nur fürs Merken.
FERN_MODUS = os.environ.get("MOMO_FERN", "alles")          # alles | lernen | aus
FERN_START = float(os.environ.get("MOMO_FERN_START", "4"))  # s: so lange darf der Server bis zum ersten Zeichen brauchen (MESSEN)
FERN_PAUSE = 120.0
LOKAL = threading.RLock()                  # das lokale Modell (llama-server) ist belegt: Anfrage oder Modellwechsel läuft
FERN_TOKEN = int(os.environ.get("MOMO_FERN_TOKEN", "500"))   # Obergrenze je Antwort des großen Gehirns, einschließlich Nachdenken
EIGENE_WORTE = os.environ.get("MOMO_EIGENE_WORTE", "1") != "0"      # feste Sätze in eigenen Worten sagen, wenn das große Gehirn da ist
EIGEN_WORTE_S = float(os.environ.get("MOMO_EIGENE_WORTE_S", "2.5"))  # s: länger wartet Momo dafür nicht (MESSEN)
# Werte von der Seite „Einstellungen“ der Live-Ansicht (einstellungen.json) gehen vor Umgebung und Voreinstellung; sie gelten
# ab dem Start. Fehlt die Datei oder ein Wert, bleibt alles wie oben.
try:
    import einstellungen
    FERN_MODUS = einstellungen.wert("fern_modus", FERN_MODUS)
    SUCH_ORT = str(einstellungen.wert("standort", SUCH_ORT)).strip()
    STANDORT_FEST = bool(SUCH_ORT)                # leer = Momo stellt den Standort selbst fest (standort_selbst)
    einstellungen.HAKEN["standort"] = lambda v: globals().update(SUCH_ORT=str(v).strip(), STANDORT_FEST=bool(str(v).strip()))
    ZUHAUSE = str(einstellungen.wert("zuhause", ZUHAUSE)).strip()
    ZUHAUSE_ADRESSE = str(einstellungen.wert("zuhause_adresse", ZUHAUSE_ADRESSE)).strip()
    einstellungen.HAKEN["zuhause_adresse"] = lambda v: globals().__setitem__("ZUHAUSE_ADRESSE", str(v).strip())
    if hasattr(hoer, "MIKRO"):
        hoer.MIKRO["kanal"] = str(einstellungen.wert("mikro_kanal", hoer.MIKRO["kanal"]))
        einstellungen.HAKEN["mikro_kanal"] = lambda v: (hoer.MIKRO.__setitem__("kanal", str(v)), print(f"  Mikrofon-Kanal: {v}", flush=True))
    FERN_START = float(einstellungen.wert("fern_start", FERN_START))
    EIGENE_WORTE = bool(einstellungen.wert("eigene_worte", EIGENE_WORTE))
    tv_merken_umstellen(einstellungen)
    tv_merken_einschalten(einstellungen)              # wieder an (nach der Umstellung vom 16.11., damit beide Marken gesetzt sind)
    if LERNSTAND:
        try:
            for p_, f_ in LERNSTAND.offene_abschliessen(): print(f"  Lernstand: offene Stunde {p_}/{f_} abgeschlossen (Neustart)")
        except Exception as e: print("  Lernstand:", repr(e)[:100])
    TV_MERKEN = bool(einstellungen.wert("tv_merken", TV_MERKEN))
    einstellungen.HAKEN["tv_merken"] = lambda v: globals().__setitem__("TV_MERKEN", bool(v))      # gilt sofort, ohne Neustart
    if musik:
        musik.QUELLE = str(einstellungen.wert("musik_quelle", musik.QUELLE)); musik.PEGEL = float(einstellungen.wert("musik_pegel", musik.PEGEL))
    try:
        import vital as _vital
        _vital.RUECKENMARK = str(einstellungen.wert("rueckenmark", _vital.RUECKENMARK)).rstrip("/")
        def _rm_neu(v):
            _vital.RUECKENMARK = str(v or "").rstrip("/"); _vital.PI.clear()
        einstellungen.HAKEN["rueckenmark"] = _rm_neu
    except Exception: _vital = None
    einstellungen.wirksam({"standort": SUCH_ORT, "zuhause": ZUHAUSE, "zuhause_adresse": ZUHAUSE_ADRESSE, "mikro_kanal": hoer.MIKRO["kanal"] if hasattr(hoer, "MIKRO") else "mittel", "fern_modus": FERN_MODUS, "fern_start": FERN_START, "eigene_worte": EIGENE_WORTE, "tv_merken": TV_MERKEN,
                           "musik_quelle": musik.QUELLE if musik else "aus", "musik_pegel": musik.PEGEL if musik else 0.5,
                           "stimm_db": float(einstellungen.wert("stimm_db", -5.0)), "rueckenmark": _vital.RUECKENMARK if _vital else ""})
except Exception as _e:
    print(f"  Einstellungen nicht geladen ({type(_e).__name__}: {_e}) – es gelten die Voreinstellungen")
WOERTLICH = re.compile(r"Darf ich mir dein Gesicht|merken, damit ich dich wiedererkenne|Gäste-Modus|Jetzt läuft|Hier kommt|nichts gefunden|"
                       r"finde ich gerade nicht|abgebrochen|Musik ist aus|ich mach aus|such das raus|was ich finde|schalte mich aus|merke ich mir lieber nichts|Sag bitte Ja oder Nein", re.I)   # bleibt wörtlich (Einwilligung)
VERLAUF_FERN = int(os.environ.get("MOMO_FERN_VERLAUF", "40"))   # so viele Nachrichten gehen ans große Gehirn (lokal VERLAUF_MAX)
FERN = {"aus_bis": 0.0, "zuletzt": None, "n": 0, "fehler": 0, "ohne_kw": False, "pause": {}, "lokal_seit": 0.0, "angesagt": 0.0, "weg": None}


def verlauf_max():
    """Länge des Gesprächsverlaufs: lang, wenn das große Gehirn auf eigenem Server mitdenkt, sonst kurz (kleines Modell)."""
    return max(VERLAUF_MAX, VERLAUF_FERN) if FERN_MODUS == "alles" and wissen.eigenes() else VERLAUF_MAX


def fern_gehirn(zweck="reden", nach=None):
    """Der eigene Server, der gerade dran ist: der erste Weg (PRIO), der nicht in der Pause nach einem Fehler steckt.
    nach=q: der nächste Weg hinter q (für den zweiten Versuch). Mehrere Wege = dieselbe Maschine über den Tailscale-Tunnel
    und über die öffentliche Adresse."""
    if FERN_MODUS == "aus" or (zweck == "reden" and FERN_MODUS != "alles"): return None
    wege = wissen.eigene() if hasattr(wissen, "eigene") else ([wissen.eigenes()] if wissen.eigenes() else [])
    if nach is not None: wege = wege[wege.index(nach) + 1:] if nach in wege else []
    jetzt = time.monotonic()
    for q in wege:
        if jetzt >= FERN["pause"].get(q.get("NAME"), 0.0): return q
    return None


def _fern_anfrage(q, body, timeout):
    kopf = {"Content-Type": "application/json", "User-Agent": "Momo/1.0"}
    if q.get("TOKEN"): kopf["Authorization"] = "Bearer " + q["TOKEN"]
    body = dict(body, model=q["MODELL"])
    if FERN["ohne_kw"]: body.pop("chat_template_kwargs", None); body.pop("stream_options", None)
    if time.monotonic() < FERN.get("ohne_werkzeug", 0.0): body.pop("tools", None); body.pop("tool_choice", None)
    url = q["URL"].rstrip("/") + "/v1/chat/completions"
    def los(b_): return urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(b_).encode(), headers=kopf), timeout=timeout)
    try:
        return los(body)
    except urllib.error.HTTPError as e:
        if e.code not in (400, 422): raise
        grund = ""
        try: grund = " ".join(e.read(300).decode("utf-8", "replace").split())[:160]
        except Exception: pass
        wz, kw = ("tools", "tool_choice"), ("chat_template_kwargs", "stream_options")
        for weg in ([wz] if "tools" in body else []) + ([kw] if any(k in body for k in kw) else []) + ([wz + kw] if "tools" in body and any(k in body for k in kw) else []):
            b2 = {k: v for k, v in body.items() if k not in weg}
            try:
                r = los(b2)
            except urllib.error.HTTPError as e2:
                if e2.code not in (400, 422): raise
                continue
            if "tools" in weg: FERN["ohne_werkzeug"] = time.monotonic() + 3600      # in einer Stunde noch einmal versuchen
            if kw[0] in weg: FERN["ohne_kw"] = True
            print(f"  Großes Gehirn {q.get('NAME')}: HTTP {e.code}" + (f" ({grund})" if grund else "") + ", weiter ohne "
                  + " und ".join((["Werkzeuge"] if "tools" in weg else []) + (["chat_template_kwargs/stream_options"] if kw[0] in weg else [])))
            return r
        raise


def _fern_fehler(q, e):
    FERN["pause"][q.get("NAME")] = time.monotonic() + FERN_PAUSE; FERN["fehler"] += 1
    sonst = fern_gehirn(nach=q)
    print(f"  Großes Gehirn {q.get('NAME')} antwortet nicht ({repr(e)[:120]}): "
          + (f"weiter über {sonst.get('NAME')}" if sonst else "lokal weiter") + f", neuer Versuch in {FERN_PAUSE:.0f} s")


class OhneAufruftext:
    """Nimmt Werkzeug-Aufrufe aus dem Textstrom, die das große Gehirn als Text schreibt. 22 am Gerät: In der zweiten Runde
    (Ergebnis liegt vor, keine Werkzeuge mehr erlaubt) kam „<tool_call><function=ueberblick>…“, und Momo las „toolcall functionueberblick“ vor."""
    ANFANG = ("<tool_call>", "<function=")

    def __init__(self): self.rest, self.ende, self.weg = "", None, 0

    def __call__(self, stueck, schluss=False):
        self.rest += stueck; aus = ""
        while self.rest:
            if self.ende:                                  # mitten im Aufruf: bis zu seinem Ende verwerfen
                i = self.rest.find(self.ende)
                if i < 0: self.rest = "" if schluss else self.rest[-len(self.ende):]; break
                self.rest, self.ende = self.rest[i + len(self.ende):], None
                continue
            treffer = [(self.rest.find(a), a) for a in self.ANFANG if a in self.rest]
            if treffer:
                i, a = min(treffer); aus += self.rest[:i]; self.rest = self.rest[i + len(a):]; self.weg += 1
                self.ende = "</tool_call>" if a == "<tool_call>" else "</function>"
                continue
            i = self.rest.rfind("<")                       # ein angefangenes „<tool_“ wartet auf das nächste Stück
            if not schluss and i >= 0 and any(a.startswith(self.rest[i:]) for a in self.ANFANG): aus += self.rest[:i]; self.rest = self.rest[i:]
            else: aus += self.rest; self.rest = ""
            break
        return aus


def _fern_strom(q, nachrichten, werkzeuge=None):
    """Antwort vom eigenen Server streamen: liefert ("text", Stück) laufend und am Ende ("werkzeuge", [Aufrufe]).
    Wirft eine Ausnahme, solange noch nichts kam (dann übernimmt der zweite Weg oder lokal)."""
    body = {"messages": nachrichten, "temperature": 0.7, "top_p": 0.9, "max_tokens": FERN.get("token") or FERN_TOKEN, "stream": True,
            "chat_template_kwargs": {"enable_thinking": False}, "stream_options": {"include_usage": True}}
    if werkzeuge: body.update(tools=werkzeuge, tool_choice="auto")
    kam, nutz, text_aus, aufrufe, schluss, unlesbar = False, None, [], {}, None, 0
    ohne_aufruf = OhneAufruftext()
    FERN["strom"] = None
    try:
        with _fern_anfrage(q, body, FERN_START) as r:
            for zeile in r:
                zeile = zeile.decode(errors="replace").strip()
                if not zeile.startswith("data:"): continue
                daten = zeile[5:].strip()
                if daten == "[DONE]": schluss = schluss or "DONE"; break
                try:
                    j = json.loads(daten)
                    if j.get("usage"): nutz = j["usage"]              # letzter Block: Token-Zahlen des Servers
                    d = j["choices"][0].get("delta", {})
                    if j["choices"][0].get("finish_reason"): schluss = j["choices"][0]["finish_reason"]
                except json.JSONDecodeError: unlesbar += 1; continue      # eine Zeile, die sich nicht lesen ließ: ihr Text fehlt in der Antwort
                except (KeyError, IndexError): continue
                if d.get("content"):
                    kam = True; text_aus.append(d["content"])
                    if (x := ohne_aufruf(d["content"])): yield "text", x
                for tc in d.get("tool_calls") or []:
                    a_ = aufrufe.setdefault(tc.get("index", 0), {"id": "", "function": {"name": "", "arguments": ""}})
                    if tc.get("id"): a_["id"] = tc["id"]
                    f_ = tc.get("function") or {}
                    if f_.get("name"): a_["function"]["name"] += f_["name"]
                    if f_.get("arguments"): a_["function"]["arguments"] += f_["arguments"]
    except GeneratorExit:                              # Momo hat genug gehört (MAX_SAETZE): Strom wird beendet
        ST(q.get("MODELL"), f"Server {q.get('NAME')}", None, None, nachrichten, "".join(text_aus)); raise
    except Exception as e:
        if not kam and not aufrufe: raise
        print(f"  Großes Gehirn {q.get('NAME')}: Strom abgebrochen ({repr(e)[:80]})")
    if not kam and not aufrufe: raise RuntimeError("leere Antwort")
    if (x := ohne_aufruf("", schluss=True)): yield "text", x
    if ohne_aufruf.weg: print(f"  (Werkzeug-Aufruf als Text verworfen: „{''.join(text_aus)[-120:]}“)", flush=True)
    # am Gerät: „Freut mich auch, dass du da“ – die Antwort hörte mitten im Satz auf, im Protokoll stand kein Grund.
    # Endet der Strom ohne Abschluss des Servers (Verbindung vorher zu) oder an der Token-Grenze, steht das jetzt da.
    FERN["strom"] = {"schluss": schluss, "unlesbar": unlesbar, "ein": (nutz or {}).get("prompt_tokens"), "aus": (nutz or {}).get("completion_tokens")}
    if kam and (schluss in (None, "length") or unlesbar):
        print(f"  Großes Gehirn {q.get('NAME')}: Antwort " + ("an der Token-Grenze abgeschnitten" if schluss == "length" else "endete ohne Abschluss des Servers (Verbindung vorher zu)"
              if schluss is None else f"mit Abschluss „{schluss}“")
              + (f", {unlesbar} Zeile(n) des Stroms nicht lesbar" if unlesbar else "") + f" nach {len(''.join(text_aus))} Zeichen: „…{''.join(text_aus)[-40:]}“"
              + (f" (Eingabe {nutz.get('prompt_tokens')} Token, Ausgabe {nutz.get('completion_tokens')} Token)" if nutz else "") + f"; Prompt {prompt_zeichen(nachrichten, werkzeuge)} Zeichen", flush=True)
    ST(q.get("MODELL"), f"Server {q.get('NAME')}", (nutz or {}).get("prompt_tokens"), (nutz or {}).get("completion_tokens"), nachrichten, "".join(text_aus))
    yield "werkzeuge", [aufrufe[k] for k in sorted(aufrufe) if aufrufe[k]["function"]["name"]]


FERN_RESERVE = 600                 # Token: Platz für die Antwort (bis MAX_WOERTER_GROSS) und Unschärfe der Schätzung
ZEICHEN_JE_TOKEN = 3.0             # vorsichtig geschätzt (deutscher Text liegt bei rund 3,2 Zeichen je Token)
KONTEXT_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "fern_kontext.json")
GEDAECHTNIS_MARKE = " Aus deinem Gedächtnis (nur nutzen, wenn es passt): "


def prompt_zeichen(nachrichten, werkzeuge=None):
    """Länge des Prompts in Zeichen (Texte der Nachrichten und die Beschreibung der Werkzeuge)."""
    n = sum(len(m["content"]) if isinstance(m.get("content"), str) else sum(len(x.get("text", "")) for x in m.get("content") or [] if isinstance(x, dict)) for m in nachrichten)
    return n + (len(json.dumps(werkzeuge, ensure_ascii=False)) if werkzeuge else 0)


def prompt_einpassen(nachrichten, kontext, werkzeuge=None):
    """Den Prompt so kürzen, dass er mit FERN_RESERVE in kontext Token passt. → (Nachrichten, Stufe).
    Stufe 0: unverändert. 1: der Zusatz aus dem Gedächtnis in der letzten Nachricht ist auf 600 Zeichen gekürzt. 2: Verlauf nur noch die
    letzten 8 Nachrichten. 3: die letzten 4. 4: nur Systemtext und die letzte Nachricht. Systemtext und die letzte Nachricht bleiben immer.
    kontext None: keine Grenze belegt, nichts kürzen."""
    if not kontext: return nachrichten, 0
    platz = (kontext - max(FERN_RESERVE, (FERN.get("token") or 0) + 100)) * ZEICHEN_JE_TOKEN      # lange Antwort: mehr Platz freihalten
    passt = lambda n: prompt_zeichen(n, werkzeuge) <= platz
    if passt(nachrichten): return nachrichten, 0
    kopf = [m for m in nachrichten[:1] if m.get("role") == "system"]
    mitte, letzte = nachrichten[len(kopf):-1], dict(nachrichten[-1])
    t = letzte.get("content")
    if isinstance(t, str) and GEDAECHTNIS_MARKE in t:
        a = t.index(GEDAECHTNIS_MARKE) + len(GEDAECHTNIS_MARKE); b = t.find("]\n", a)
        if b > a + 600: letzte["content"] = t[:a] + t[a:a + 600].rsplit(" ", 1)[0] + " …" + t[b:]
    n = kopf + mitte + [letzte]
    if passt(n): return n, 1
    for stufe, behalten in ((2, 8), (3, 4), (4, 0)):
        n = kopf + (mitte[-behalten:] if behalten else []) + [letzte]
        while n[len(kopf):-1] and n[len(kopf)].get("role") in ("assistant", "tool"): n = kopf + n[len(kopf) + 1:]      # der Verlauf beginnt mit einem Satz des Menschen
        if passt(n): return n, stufe
    return n, 4


def kontext_lernen(strom, grenze=None):
    """Die Grenze des Servers lernen, aber nur aus einem Beleg: Der Server meldet das Ende „length“ und die Token dazu, und die Antwort
    hat ihre eigene Obergrenze (grenze = max_tokens des Abrufs, sonst FERN_TOKEN) nicht erreicht. Dann ist Eingabe + Ausgabe der
    Kontext. strom: {"schluss", "ein", "aus"}. Die gemerkte Grenze wird nur kleiner, nie größer. → eben gelernte Grenze oder None."""
    s = strom or {}
    ein, aus = s.get("ein"), s.get("aus") or 0
    if s.get("schluss") != "length" or not ein or aus >= (grenze or FERN.get("token") or FERN_TOKEN) - 5: return None
    neu = int(ein + aus)
    if not 1000 <= neu <= 400000: return None
    alt = FERN.get("kontext")
    if alt and alt <= neu: return None
    FERN["kontext"] = neu
    try:
        os.makedirs(os.path.dirname(KONTEXT_DATEI), exist_ok=True)
        json.dump({"kontext": neu, "zeit": time.strftime("%d.%m.%Y %H:%M"), "eingabe": ein, "ausgabe": aus}, open(KONTEXT_DATEI, "w", encoding="utf-8"))
    except Exception: pass
    print(f"  Großes Gehirn: Der Server hat eine Antwort nach {aus} Token abgeschnitten (Ende „length“, Eingabe {ein} Token): Er fasst je Anfrage {neu} Token. "
          f"Ab jetzt hält Momo seine Prompts unter rund {neu - FERN_RESERVE} Token (weniger Verlauf und Gedächtnis). Mehr Kontext am Server macht das unnötig.", flush=True)
    E("info", f"Großes Gehirn: Kontext des Servers {neu} Token (belegt), Prompts werden eingepasst")
    return neu


def kontext_laden():
    """Beim Start: die gemerkte Grenze lesen. MOMO_FERN_KONTEXT (Token) geht vor, 0 = keine Grenze."""
    env = os.environ.get("MOMO_FERN_KONTEXT")
    if env is not None:
        FERN["kontext"] = int(env) or None; return FERN["kontext"]
    try: FERN["kontext"] = int(json.load(open(KONTEXT_DATEI, encoding="utf-8")).get("kontext") or 0) or None
    except Exception: FERN["kontext"] = None
    return FERN["kontext"]


def strom_abgebrochen(strom, rest):
    """Ist die Antwort des großen Gehirns mitten im Satz abgerissen? Ja, wenn der Strom ohne Abschluss des Servers endete, an der
    Token-Grenze abgeschnitten wurde oder Zeilen nicht lesbar waren, und der letzte Satz ohne Satzzeichen dasteht.
   ."""
    rest = (rest or "").strip()
    if not strom or not rest or rest[-1] in ".!?…:\"“”'": return False
    return strom.get("schluss") in (None, "length") or bool(strom.get("unlesbar"))


def fern_ganz(nachrichten, timeout=8, nochmal=True):
    """Dieselbe Frage noch einmal an das große Gehirn, ohne Strom: die Antwort kommt am Stück oder gar nicht. → Text oder "".
    Schneidet der Server auch diese Antwort ab (Ende „length“), wird sie verworfen; belegt er dabei seine Grenze (kontext_lernen),
    folgt ein letzter Abruf mit eingepasstem Prompt."""
    q = fern_gehirn()
    if not q or any(isinstance(m.get("content"), list) for m in nachrichten): return ""
    try:
        with _fern_anfrage(q, {"messages": nachrichten, "temperature": 0.7, "top_p": 0.9, "max_tokens": FERN_TOKEN, "stream": False,
                               "chat_template_kwargs": {"enable_thinking": False}}, timeout) as r:
            je = json.loads(r.read().decode())
        roh = je["choices"][0]["message"].get("content") or ""
        if isinstance(roh, list): roh = " ".join(x.get("text", "") for x in roh if isinstance(x, dict))
        ue = je.get("usage") or {}
        ST(q.get("MODELL"), f"Server {q.get('NAME')}", ue.get("prompt_tokens"), ue.get("completion_tokens"), nachrichten, roh)
        roh = re.sub(r"<think>.*?</think>", "", roh, flags=re.S).strip()
        if je["choices"][0].get("finish_reason") == "length" and roh[-1:] not in ".!?…":      # auch diese Antwort ist abgeschnitten
            print(f"  Großes Gehirn: auch der zweite Abruf ist abgeschnitten („…{roh[-40:]}“, Eingabe {ue.get('prompt_tokens')} Token, Ausgabe {ue.get('completion_tokens')} Token)")
            if kontext_lernen({"schluss": "length", "ein": ue.get("prompt_tokens"), "aus": ue.get("completion_tokens")}) and nochmal:
                return fern_ganz(prompt_einpassen(nachrichten, FERN.get("kontext"))[0], timeout, nochmal=False)
            return ""
        return roh
    except Exception as e:
        print(f"  Großes Gehirn: zweiter Abruf ohne Strom nicht möglich ({repr(e)[:80]})"); return ""


def chat_strom(nachrichten, werkzeuge=True, fern_werkzeuge=None):
    """Streamt die Antwort: liefert ("text", stück) laufend und am Ende ("werkzeuge", [aufrufe]).
    werkzeuge: für das lokale Modell; fern_werkzeuge: für das große Gehirn auf dem eigenen Server (WERKZEUGE_FERN)."""
    q = fern_gehirn()
    while q and not any(isinstance(m.get("content"), list) for m in nachrichten):    # Bilder bleiben beim lokalen Seh-Modell
        kam, aufrufe = False, []
        try:
            for art, x in _fern_strom(q, nachrichten, fern_werkzeuge):
                if art == "text": kam = True; yield "text", x
                else: aufrufe = x
            FERN["zuletzt"], FERN["n"], FERN["weg"] = q.get("NAME"), FERN["n"] + 1, q.get("URL")
            if FERN["lokal_seit"]: FERN["wieder_da"] = time.monotonic() - FERN["lokal_seit"]; FERN["lokal_seit"] = 0.0
            yield "werkzeuge", aufrufe; return
        except Exception as e:
            _fern_fehler(q, e)
            if kam:
                yield "werkzeuge", []; return
            q = fern_gehirn(nach=q)                    # zweiter Weg zum selben Rechner (Tunnel oder öffentliche Adresse)
    if FERN_MODUS == "alles" and (wissen.eigene() if hasattr(wissen, "eigene") else wissen.eigenes()) and not FERN["lokal_seit"]:
        FERN["lokal_seit"] = time.monotonic()          # ab jetzt Betrieb nur mit dem Jetson (Ansage in antworten)
    FERN["zuletzt"] = None
    if len(nachrichten) > VERLAUF_MAX + 1:             # langer Verlauf fürs große Gehirn passt lokal nicht in 4k Kontext
        nachrichten = nachrichten[:1] + nachrichten[-VERLAUF_MAX:]
    with LOKAL:                                        # wartet, falls gerade der Raum-Blick das lokale Modell getauscht hat
        yield from _lokal_strom(nachrichten, werkzeuge)


def _lokal_strom(nachrichten, werkzeuge):
    """Lokales Modell (llama-server). 17 am Gerät: Der Server antwortete mit HTTP 400 (Anfrage passte nicht, Werkzeuge oder Länge),
    der Fehler lief bis main() durch und beendete das ganze Programm (Neustart durch systemd). Jetzt: einmal ohne Werkzeuge und mit kurzem Verlauf
    neu versuchen, sonst ein kurzer Satz statt Absturz."""
    try:
        yield from _lokal_strom_roh(nachrichten, werkzeuge); return
    except urllib.error.HTTPError as e:
        print(f"  Lokales Gehirn: HTTP {e.code} – neuer Versuch ohne Werkzeuge, mit kurzem Verlauf", flush=True)
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        print(f"  Lokales Gehirn: {repr(e)[:100]} – neuer Versuch", flush=True)
    try:
        yield from _lokal_strom_roh(nachrichten[:1] + nachrichten[-3:], None); return
    except Exception as e:
        print(f"  Lokales Gehirn: auch der zweite Versuch scheiterte ({repr(e)[:100]})", flush=True)
        E("fehler", f"lokales Gehirn: {repr(e)[:80]}")
    yield "text", "Da hänge ich gerade. Sag es bitte gleich noch einmal."
    yield "werkzeuge", []


def _lokal_strom_roh(nachrichten, werkzeuge):
    req = urllib.request.Request(f"http://127.0.0.1:{lokal_port(nachrichten)}/v1/chat/completions", data=_body(nachrichten, werkzeuge, True),
                                 headers={"Content-Type": "application/json"})
    aufrufe, frueh = {}, False
    with urllib.request.urlopen(req, timeout=90) as r:
        for zeile in r:
            zeile = zeile.decode(errors="replace").strip()
            if not zeile.startswith("data:"): continue
            daten = zeile[5:].strip()
            if daten == "[DONE]": break
            try:
                j = json.loads(daten)
                if j.get("timings"):                                    # llama.cpp: Prompt neu gerechnet, Token/s
                    ZEITEN.update(j["timings"]); z_ = j["timings"]
                    ST(_lokal_name(nachrichten), "Jetson", (z_.get("prompt_n") or 0) + (z_.get("cache_n") or 0), z_.get("predicted_n") or 0)
                d = j["choices"][0].get("delta", {})
            except (json.JSONDecodeError, KeyError, IndexError): continue
            if d.get("content"):
                if aufrufe and not frueh:                 # Werkzeuge kamen vor dem Text: sofort ausführen (Gesicht passt zum ersten Satz)
                    frueh = True; yield "werkzeuge", [aufrufe[k] for k in sorted(aufrufe)]
                yield "text", d["content"]
            for tc in d.get("tool_calls") or []:
                a = aufrufe.setdefault(tc.get("index", 0), {"id": "", "function": {"name": "", "arguments": ""}})
                if tc.get("id"): a["id"] = tc["id"]
                f = tc.get("function") or {}
                if f.get("name"): a["function"]["name"] += f["name"]
                if f.get("arguments"): a["function"]["arguments"] += f["arguments"]
    yield "werkzeuge", [aufrufe[k] for k in sorted(aufrufe)]


WERKZEUG_TEXT = re.compile(r"\(?\s*\b(gesicht|antennen)\b\s*[):]\s*([a-zäöüß_]+)?|"
                           r"\(\s*(merken|kennenlernen|vergessen|grosshirn|suchen)\s*\)()", re.I)   # Qwen3-1.7B schrieb „(gesicht) freude (Hallo! …)“ als Text


GEFUEHL_WORTE = [("lachen", r"\b(haha|hihi|hehe|lustig|witzig|funny|lol|jaja|gracioso|buồn cười)\b"),
                 ("traurig", r"\b(leider|schade|traurig|sorry to hear|sad|unfortunately|lo siento|triste|désolé|buồn|rất tiếc)\b"),
                 ("verwirrt", r"\b(hä|häh|hm+\?|wie bitte|verstehe ich nicht)\b"), ("erschrocken", r"\b(huch|ach du schreck|oh nein)\b"), ("ueberrascht", r"\b(wow|echt jetzt|krass|whoa)\b"),
                 ("verliebt", r"\b(lieb dich|mag dich|süß)\b"), ("stolz", r"\b(geschafft|stolz)\b"),
                 ("freude", r"\b(juhu|toll|super|cool|schön|hallo|hey|yay|klasse|prima)\b")]


def gefuehl(satz):
    """Gesichtsausdruck zum Satz: [marke] am Anfang, sonst aus Wörtern und Satzzeichen (Fragen → neugierig)."""
    m = re.match(r"\s*\[(\w+)\]", satz or "")
    if m:
        marke = m.group(1).lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")      # [wütend] → wuetend
        marke = MARKE_FREMD.get(marke, marke)                                                                  # [happy], [feliz] → freude
        if marke in AUSDRUECKE: return marke
    t = (satz or "").lower()
    for aus, muster in GEFUEHL_WORTE:
        if re.search(muster, t): return aus
    return "neugierig" if "?" in t else "freude" if "!" in t else "spricht"


def sauber(t):
    t = re.sub(r"<think>.*?</think>", "", t or "", flags=re.S)
    t = WERKZEUG_TEXT.sub("", t)                                # als Text geschriebene Werkzeug-Aufrufe nicht vorlesen
    t = re.sub(r"\[[^\]]{0,200}\]", "", t)                       # [freude], [Hinweis …], [Lage …] nie vorlesen
    t = re.sub(r"[*_#`>\[\]()]", "", t)
    t = t.replace("’", "'")                                     # „Let’s“, „I’m“ kamen als „Lets“, „Im“ an (Apostroph U+2019 fiel weg)
    t = re.sub(r"[\u2e80-\u9fff\u3040-\u30ff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef]+", "", t)   # chinesische/japanische/koreanische Zeichen: kann
    t = re.sub(r"[^\w\s.,!?;:'\"„“‚‘–-]", "", t)            # Emojis und Sonderzeichen (würden vorgelesen)
    return " ".join(t.split())


FUELLER_AN = os.environ.get("MOMO_FUELLER", "0") == "1"
FUELLER = ["Hm.", "Moment.", "Oh!", "Ja?", "Mal sehen."]      # sofort abspielbar, während Qwen3 denkt
FLOSKEL_AN = os.environ.get("MOMO_FLOSKEL", "1") == "1"
FILMEN_RUHE = 5.0      # s: so lange darf niemand gesprochen haben, bevor Momo etwas übers Filmen sagt (Whisper braucht bis 4 s)
RUHE_WARTEN = os.environ.get("MOMO_RUHE_WARTEN", "1") == "1"      # erst reden, wenn niemand mehr spricht (ruhe_abwarten)
RUHE_PAUSE, RUHE_MAX = 0.5, 8.0                                   # s Ruhe, bevor er anfängt; höchstens so lange wartet er (MESSEN)
FLOSKEL_NACH = float(os.environ.get("MOMO_FLOSKEL_NACH", "1.5"))     # s nach Beginn der Verarbeitung; nur, wenn dann noch kein Satz vom Gehirn da ist.
FLOSKEL_FRAGE = ["Hm, gute Frage.", "Oh, Moment.", "Lass mich kurz überlegen.", "Gute Frage, Moment."]
FLOSKEL_SONST = ["Hm, Moment.", "Okay, Moment.", "Aha. Moment."]
FRAGE_ANFANG = re.compile(r"^\W*(momo\W+)?(wer|wie|was|wo|wann|warum|wieso|weshalb|welche\w*|wieviel\w*|kannst|weißt|weisst|hast|bist|gibt|ist|sind|darf|soll|magst)\b", re.I)


THEMA_NICHT = {"Momo", "Frage", "Fragen", "Moment", "Internet", "Danke", "Bitte", "Mal", "Ahnung", "Sie", "Ihnen", "Ihr", "Ihre"}


def thema_aus(text, namen=()):
    """Worum geht es? Letztes großgeschriebenes Wort, das nicht am Satzanfang steht (Whisper schreibt Hauptwörter groß). → Wort oder None."""
    weg = THEMA_NICHT | {t for n in namen if n for t in n.split()}
    treffer = [m.group(1) for m in re.finditer(r"(?<=[a-zäöüß0-9,] )([A-ZÄÖÜ][a-zäöüß]{3,}(?:-[A-ZÄÖÜ]?[a-zäöüß]+)*)\b", text or "")]
    treffer = [t for t in treffer if t not in weg]
    return treffer[-1] if treffer else None


def nachschau_satz(text, suche, namen=()):
    """Überbrückt das Nachsehen und nennt das Thema („Sülze? Moment, ich schau mal nach.“), damit klar bleibt, worum es geht."""
    satz, th = ("Moment, ich schau mal nach." if suche else "Moment, da denk ich mal genauer nach."), thema_aus(text, namen)
    return f"{th}? {satz}" if th else satz


def floskel_waehlen(text, zuletzt=None):
    """Kurze Floskel zum Satz (Frage oder nicht), nie zweimal dieselbe hintereinander."""
    vorrat = FLOSKEL_FRAGE if ((text or "").rstrip().endswith("?") or FRAGE_ANFANG.search(text or "")) else FLOSKEL_SONST
    return random.choice([f for f in vorrat if f != zuletzt] or vorrat)


# Zögern statt Antwort.
# Ein Satz, der nur aus Zögern besteht, ist noch keine Antwort: Momo wartet, statt darauf zu antworten (Simulation F1/F2: „Äh, hm.“ und
# „Oh, gute Frage.“ gingen ans Gehirn, die Antwort darauf kam, während der Mensch noch nachdachte). „Ja“, „Nein“, „Mhm“, „Okay“ sind Antworten.
ZOEGERN_TEIL = (r"ä+h+m*|e+h+m*|ö+h+m*|h+m+|hmm+|o+h+|a+h+|puh+|boah?|tja|na ja|naja|also|ähm also|gute frage|schwierige frage|interessante frage"
                r"|moment(chen)?|warte( mal| kurz)?|wart mal|lass mich (mal |kurz )?(überlegen|nachdenken|ueberlegen)|ich (muss|überlege|ueberlege|denk\w*)( mal| kurz)?( nach| überlegen)?"
                r"|wie soll ich sagen|keine ahnung,? warte|oh gott|ach du|äh+ ja wie|gute frage eigentlich|da muss ich (überlegen|nachdenken)|mal überlegen|lass mal überlegen")
ZOEGERN = re.compile(r"^\W*(?:(?:" + ZOEGERN_TEIL + r")\W*)+$", re.I)
ZOEGERN_WARTEN = 30.0                    # s: so lange gilt ein Zögern als Anfang der Antwort, die danach kommt
FRAGE_WARTEN = 60.0


def zoegern(text):
    """Besteht der Satz nur aus Zögern („Äh, hm.“, „Oh, gute Frage.“, „Moment, lass mich überlegen.“)?"""
    return bool(text and ZOEGERN.match(text.strip()))


def schmollen_faellig(seit_frage):
    """Darf Momo schmollen, weil auf seine Frage niemand geantwortet hat? Erst nach FRAGE_WARTEN s (Menschen brauchen manchmal länger)."""
    return seit_frage >= FRAGE_WARTEN
FEST = ["Hallo!"]
BERUEHRUNG = os.environ.get("MOMO_BERUEHRUNG", "1") != "0"     # auf Berührung reagieren (Einstellung „beruehrung“ geht vor)
BERUEHR_KURZ, BERUEHR_LANG = 6, 12       # so viele Meldungen in 60 s bzw. 10 min, ohne dass jemand im Bild war: keine echten Berührungen
BERUEHR_RUHE = 300.0                     # s ohne Meldung, bis Momo wieder auf Berührung reagiert
BERUEHR_SAGEN = 8.0                      # s zwischen zwei gesprochenen Reaktionen
_BERUEHR_L = threading.Lock()
BLICK_LAUSCH = os.environ.get("MOMO_BLICK_LAUSCH", "1") != "0"
RAUM_MUSIK = os.environ.get("MOMO_RAUM_MUSIK", "1") != "0"      # Musik im Raum: mitwippen, ab und zu eine Bemerkung (Einstellung „raum_musik“)
try:                                     # steht hier und nicht im Block „Werte von der Seite Einstellungen“ weiter oben: dort gibt es BERUEHRUNG noch nicht
    BERUEHRUNG = BERUEHRUNG and bool(einstellungen.wert("beruehrung", True))
    einstellungen.HAKEN["beruehrung"] = lambda v: globals().__setitem__("BERUEHRUNG", bool(v))
    try:
        if einstellungen.hf_anwenden(): print("  Hugging Face: hinterlegter Token gilt für das Laden von Stimmen und Modellen")
    except Exception as _e3: print(f"  Hugging-Face-Token nicht gesetzt ({type(_e3).__name__})")
    if kontext_laden(): print(f"  Großes Gehirn: gemerkte Grenze des Servers {FERN['kontext']} Token je Anfrage, Prompts werden eingepasst")
    GERAEUSCHE_AN = GERAEUSCHE_AN and bool(einstellungen.wert("geraeusche", True))      # MOMO_GERAEUSCHE=0 gewinnt
    einstellungen.HAKEN["geraeusche"] = lambda v: globals().__setitem__("GERAEUSCHE_AN", bool(v) and os.environ.get("MOMO_GERAEUSCHE", "1") != "0")
    BELEG_AN = BELEG_AN and bool(einstellungen.wert("wer_spricht", True))                # MOMO_WER_SPRICHT=0 gewinnt
    einstellungen.HAKEN["wer_spricht"] = lambda v: globals().__setitem__("BELEG_AN", bool(v) and os.environ.get("MOMO_WER_SPRICHT", "1") != "0")
    UNTERRICHT_AN = UNTERRICHT_AN and bool(einstellungen.wert("unterricht", True))      # MOMO_UNTERRICHT=0 gewinnt
    einstellungen.HAKEN["unterricht"] = lambda v: globals().__setitem__("UNTERRICHT_AN", bool(v) and os.environ.get("MOMO_UNTERRICHT", "1") != "0")
    einstellungen.HAKEN["vorfuehr"] = lambda v: MOMO.vorfuehr_setzen(bool(v), merken=False) if MOMO is not None else None
    VERTRAUT_AN = VERTRAUT_AN and bool(einstellungen.wert("vertrautheit", True))         # MOMO_VERTRAUT=0 gewinnt
    einstellungen.HAKEN["vertrautheit"] = lambda v: globals().__setitem__("VERTRAUT_AN", bool(v) and os.environ.get("MOMO_VERTRAUT", "1") != "0")
    GESTEN_AN = GESTEN_AN and bool(einstellungen.wert("gesten", True))                   # MOMO_GESTEN=0 gewinnt
    einstellungen.HAKEN["gesten"] = lambda v: globals().__setitem__("GESTEN_AN", bool(v) and os.environ.get("MOMO_GESTEN", "1") != "0")
    UNTERBRECHEN_AN = bool(einstellungen.wert("unterbrechen", True))
    einstellungen.HAKEN["unterbrechen"] = lambda v: globals().__setitem__("UNTERBRECHEN_AN", bool(v))
    if UNTERBRECHEN_SELBST: os.environ["MOMO_WECK_BEIM_SPRECHEN"] = "messen"      # die Namens-Erkennung läuft beim Sprechen mit; ob abgebrochen wird, entscheidet unterbrechen_takt
    KOERPER_MELDEN = KOERPER_MELDEN and bool(einstellungen.wert("koerper_melden", True))      # MOMO_KOERPER_MELDEN=0 gewinnt
    einstellungen.HAKEN["koerper_melden"] = lambda v: globals().__setitem__("KOERPER_MELDEN", bool(v) and os.environ.get("MOMO_KOERPER_MELDEN", "1") != "0")
    ZUSCHAUEN = ZUSCHAUEN and bool(einstellungen.wert("zuschauen", True))      # MOMO_ZUSCHAUEN=0 gewinnt
    einstellungen.HAKEN["zuschauen"] = lambda v: globals().__setitem__("ZUSCHAUEN", bool(v) and os.environ.get("MOMO_ZUSCHAUEN", "1") != "0")
    RAUM_MUSIK = RAUM_MUSIK and bool(einstellungen.wert("raum_musik", True))      # MOMO_RAUM_MUSIK=0 gewinnt
    einstellungen.HAKEN["raum_musik"] = lambda v: globals().__setitem__("RAUM_MUSIK", bool(v) and os.environ.get("MOMO_RAUM_MUSIK", "1") != "0")
    BLICK_LAUSCH = BLICK_LAUSCH and bool(einstellungen.wert("blick_lausch", True))      # MOMO_BLICK_LAUSCH=0 gewinnt; Musik kurz leise, wenn jemand nah vor ihm steht und ihn ansieht
    einstellungen.HAKEN["blick_lausch"] = lambda v: globals().__setitem__("BLICK_LAUSCH", bool(v) and os.environ.get("MOMO_BLICK_LAUSCH", "1") != "0")
    try:
        import echo as _echo                           # Echo-Unterdrückung (echo.py): Einstellung „echo_abzug“, MOMO_ECHO=0 gewinnt
        _echo.AN = _echo.AN and bool(einstellungen.wert("echo_abzug", True))
        einstellungen.HAKEN["echo_abzug"] = lambda v: setattr(_echo, "AN", bool(v) and os.environ.get("MOMO_ECHO", "1") != "0")
    except Exception as _e2: print(f"  Echo-Unterdrückung nicht geladen ({type(_e2).__name__})")
except Exception as _e:
    print(f"  Einstellung „beruehrung“ nicht geladen ({type(_e).__name__})")


GERAEUSCH_MUSIK_S = 120.0                  # s nach Musik im Raum keine Frage nach einem Geräusch
GERAEUSCH_GESPRAECH_S = 30.0               # s nach fremden Sätzen (Menschen reden miteinander) keine Frage


def geraeusch_frage_darf(momo, jetzt):
    """Darf Momo nach einem unbekannten Geräusch fragen? Nicht bei Musik im Raum (29: Tom spielte Gitarre,
    Momo fragte „Was brummt da?“), nicht während Menschen miteinander reden und nicht im Telefonat."""
    if getattr(momo, "raum_musik_an", False) or jetzt - getattr(momo, "raum_musik_t", -1e9) < GERAEUSCH_MUSIK_S: return False
    if jetzt < getattr(momo, "telefon_bis", 0.0) or jetzt < getattr(momo, "medien_bis", 0.0): return False
    if sum(1 for t in getattr(momo, "fremd_t", []) if jetzt - t < GERAEUSCH_GESPRAECH_S) >= 2: return False
    return True


def beruehrung_pruefen(zeiten, jetzt, mensch, stumm_bis, an=True):
    """Gilt diese Berührung? zeiten: Zeitpunkte der Meldungen der letzten 10 min (mit dieser), mensch: war in den letzten 60 s ein
    Gesicht im Bild, stumm_bis: bis wann Momo Berührungen übergeht. → (gilt, stumm_bis neu, Meldung fürs Protokoll oder None)"""
    if not an: return False, stumm_bis, None
    if jetzt < stumm_bis: return False, jetzt + BERUEHR_RUHE, None            # es kommt weiter etwas: die Ruhezeit beginnt von vorn
    kurz, lang = sum(1 for t in zeiten if jetzt - t <= 60.0), sum(1 for t in zeiten if jetzt - t <= 600.0)
    if not mensch and (kurz >= BERUEHR_KURZ or lang >= BERUEHR_LANG):
        return False, jetzt + BERUEHR_RUHE, (f"Berührung: {kurz} Meldungen in 60 s und {lang} in 10 min, aber niemand im Bild. Das Display meldet Berührungen, "
                                              f"die keine sind. Ich reagiere erst wieder darauf, wenn es {int(BERUEHR_RUHE / 60)} min still war")
    return True, stumm_bis, None


BERUEHRT = {"stroke": ["Hihi, das kitzelt!", "Oh, das ist schön.", "Mehr davon!"],       # gestreichelt
            "double_tap": ["Hihi!", "Hey, du!"], "wach": ["Oh! Hallo!", "Huch, da bin ich!"]}


# ------------------------------------------------------------------ Hören (mit Pause, solange er spricht)
def hoeren(karte, schwelle, spricht):
    """Sätze aus sprachbefehl_test.saetze. Darin ist nie Ton, der aufgenommen wurde, während Momo sprach (Marke je Block, siehe dort).
    Ein Satz, der fertig wird, während Momo spricht, ist darum ein Satz des Menschen: entweder beendet von Momos Sprechbeginn
    18:52:16 „nicht ausgewertet“)."""
    for art, pcm in hoer.saetze(karte, schwelle, stumm=spricht):
        if spricht.is_set():
            if art != "satz": continue     # Sprechbeginn, Ruf und Kurzes während Momos Rede: nichts (seine eigene Stimme)
            print("  (Satz endete, während Momo selbst sprach: wird ausgewertet, Momos Stimme ist nicht darin)", flush=True)
        yield art, pcm


# ------------------------------------------------------------------ Ablauf
class _Gesperrt:
    """Serielle Leitung zum Gesicht mit Schreibsperre: Mund (30 Hz), Blick, Ausdruck und Schlaf-Auffrischen kommen aus
    verschiedenen Fäden; ohne Sperre könnten sich zwei JSON-Zeilen mischen."""
    def __init__(self, s): self._s, self._l = s, threading.Lock()
    def write(self, b):
        with self._l: return self._s.write(b)
    def __getattr__(self, n): return getattr(self._s, n)


class Koerper:
    """Gesicht und Antennen. Laufen nur auf der CPU und starten darum vor allen Modellen: Beim Hochfahren sieht man an
    Gesicht und Antennen, wie weit Momo ist."""
    # Schritt → (Ausdruck, Antennen-Haltung links/rechts in Grad oder None, Geste oder None)
    SCHRITTE = {
        "start":  ("muede",        ANT_AUS,    None),
        "gehirn": ("nachdenklich", (20, -12),  None),        # Qwen3 da: linke Antenne hoch
        "ohren":  ("zuhoeren",     (20, 20),   None),        # Whisper da: rechte Antenne hoch
        "stimme": ("freude",       None,       "Freuen"),    # Stimme da: Freuen-Geste
        "augen":  ("neugierig",    (10, 10),   None),        # Sehen da: Antennen neutral
        "fehler": ("traurig",      (-15, -15), "Traurig"),   # ein Teil fehlt: hängende Antennen
    }

    def __init__(self):
        g_port, self.a_port = hoer.ports()
        try:                                          # liegt eine neuere Firmware fürs Display im Programmordner: aufspielen, bevor der Port belegt ist
            import gesicht_fw
            gesicht_fw.pruefen(g_port)
        except Exception as e: print("  Gesicht-Firmware:", repr(e)[:100])
        self.g = hoer.Gesicht(g_port)
        if g_port: print(f"  Gesicht: Firmware {getattr(self.g, 'fw', None) or 'vor 3.6.0 (nennt keine Version)'}"
                         + ("" if ausdruck_fuer(getattr(self.g, "fw", None), "schmollen") == "schmollen" else "; „schmollen“ zeigt es als „traurig“, bis 3.6.0 aufgespielt ist"))
        roh0 = self.g.zeige
        def roh(ausdruck, *k, **kw):                        # ohne Antennen (für die Startschritte und das Gesicht beim Sprechen)
            ausdruck = ausdruck_fuer(getattr(self.g, "fw", None), ausdruck)
            r = roh0(ausdruck, *k, **kw)
            if ausdruck in KURZ_ZEIGEN:
                dauer, danach = KURZ_ZEIGEN[ausdruck]; gezeigt = self.g.t
                def weiter():
                    if self.g.zuletzt == ausdruck and self.g.t == gezeigt: E("gesicht", danach); roh(danach, 250)
                threading.Timer(dauer, weiter).start()
            return r
        self.roh = roh
        def zeige(ausdruck, *k, **kw):
            still = kw.pop("still", False)                  # nur das Gesicht: beim Zuhören halten die Antennen still (Servos neben dem Mikrofon)
            # Zwinkern ist ein Augenblick: das Display zeigt
            # den Ausdruck, bis ein anderer kommt. Darum folgt nach ZWINKER_S von selbst „verschmitzt“, wenn bis dahin nichts anderes kam.
            # Ab Firmware 3.6.0 zwinkert das Display selbst als Ablauf: ein
            # Auge geht einmal zu und wieder auf, danach lächelt er mit offenen Augen. Dann braucht es den Wechsel nicht.
            if ausdruck == "zwinkern" and ausdruck_fuer(getattr(self.g, "fw", None), "schmollen") != "schmollen":
                def auf_():
                    if self.g.zuletzt == "zwinkern": E("gesicht", "verschmitzt"); self.roh("verschmitzt", 150)
                threading.Timer(ZWINKER_S, auf_).start()
            if ausdruck != self.g.zuletzt or kw.get("immer"):
                E("gesicht", ausdruck)
                if self.ant and not (still and not ANT_BEIM_HOEREN): self.ant.zu_ausdruck(ausdruck)   # sonst bewegt jede Mimik die Antennen mit
            return self.roh(ausdruck, *k, **kw)
        self.g.zeige = zeige
        self.beruehrt = None                          # Rückruf für Touch-Meldungen des Gesichts (Momo.beruehrt)
        if self.g.s:
            self.g.s = _Gesperrt(self.g.s)
            threading.Thread(target=self._lesen, daemon=True).start()
            try: self.g.s.write(('{"t":"bright","pct":%d}\n{"t":"idle","on":true}\n' % GESICHT_HELL).encode())    # nach dem Ausschalten (Licht 0, Eigenleben aus)
            except Exception as e: print("  Gesicht: Licht nicht gesetzt:", repr(e)[:80])
        self.ant = None
        if self.a_port:
            try:
                import antennen
                self.ant = antennen.Antennen(self.a_port)
                print(f"  Antennen: {self.ant.da}, Gefühle über die Antennen an")
            except Exception as e:
                print("  Antennen nicht verfügbar:", e)
        # Hals und Kopf an einem eigenen Bus-Adapter am Jetson: der Kopf folgt dem Menschen
        self.hals = None
        if HALS_FOLGEN:
            try:
                import hals as hals_
                hp = hals_.port_finden()             # nicht a_port ausnehmen: der kann ein Ersatz der Antennen-Suche sein
                if hp:
                    self.hals = hals_.Hals(hp)
                    print(f"  Hals: Adapter {hp}, antworten {self.hals.da}, "
                          + ("eingerichtet" if self.hals.eingerichtet else f"nicht eingerichtet, nur {int(hals_.SICHER * 100)} % des Bereichs"), flush=True)
                else:
                    print("  Hals: kein Bus-Adapter mit den IDs 30–33 gefunden, Kopf folgt nicht", flush=True)
            except Exception as e:
                print("  Hals nicht verfügbar:", repr(e)[:100], flush=True)
        self.arme = None
        try:
            import gestik_anschluss
            hals_port = getattr(getattr(getattr(self.hals, "bus", None), "s", None), "port", None)     # pyserial: Serial.port
            # Antennen-Port nur ausnehmen, wenn dort wirklich Antennen antworten (port_finden der Antennen nimmt sonst den ersten Adapter)
            ant_port = self.a_port if (self.ant is not None and getattr(self.ant, "da", None)) else None
            self.arme = gestik_anschluss.arme_finden(ausser=(ant_port, hals_port))
        except Exception as e:
            print("  Arme nicht verfügbar:", repr(e)[:100], flush=True)

    fehler = False

    def _lesen(self):
        """Meldungen vom Gesicht: touch (tap, double_tap, long, stroke) und ready (Gesicht neu gestartet)."""
        rest = b""
        while True:
            try:
                d = self.g.s.read(512)
            except Exception as e:
                print("  Gesicht lesen:", e); time.sleep(1); continue
            if not d:
                time.sleep(0.02); continue
            rest += d
            *zeilen, rest = rest.split(b"\n")
            for z in zeilen:
                try: m = json.loads(z.decode(errors="replace"))
                except ValueError: continue
                self.g.gehoert_t = time.monotonic()               # Lebenszeichen des Displays (Momo.display, display_takt)
                if m.get("t") == "touch" and self.beruehrt:
                    threading.Thread(target=self.beruehrt, args=(m,), daemon=True).start()
                elif m.get("t") == "ready":                       # Gesicht neu gestartet: aktuellen Ausdruck wieder setzen
                    print("  Gesicht neu gestartet:", m); E("info", "Gesicht neu gestartet")
                    self.roh(self.g.zuletzt or "neutral", immer=True)
                    try: self.g.s.write(b'{"t":"ping"}\n')         # Version neu erfragen (nach einem Firmware-Update)
                    except Exception: pass
                elif m.get("t") == "pong" and m.get("fw"): self.g.fw = m["fw"]

    def schritt(self, name, text=""):
        ausdruck, haltung, geste = self.SCHRITTE[name]
        print(f"Start: {name}{' – ' + text if text else ''}"); E("info", f"Start: {name} {text}")
        if name == "fehler": self.fehler = True
        elif self.fehler: return                      # Fehlerbild bleibt stehen, bis Momo spricht oder reagiert
        try:
            self.roh(ausdruck, immer=True)
            if self.ant and geste: self.ant.geste(geste)
            if self.ant and haltung: self.ant.haltung(*haltung, dauer=0.6)
        except Exception as e:
            print("  Körper:", e)


class Momo:

    @property
    def gespraechspartner(self): return getattr(self, "_partner", None)

    @gespraechspartner.setter
    def gespraechspartner(self, p):                  # gesetzt wird er nur, wenn Gesicht oder Stimme ihn gerade belegen
        self._partner, self.partner_t = p, (time.monotonic() if p else -1e9)

    def fremde_stimme(self, name):
        """Passt die Stimme des eben gehörten Satzes sicher nicht zu name (deutlich andere Tonhöhe, stimmerkennung.anders_hoch)?
        antwortete „Klar, du bist Tom“."""
        sl = (getattr(STIMMEN, "LETZTER", None) or {}) if STIMMEN and not self.gast else {}
        if not name or name not in (sl.get("veto") or []) or time.time() - sl.get("t", 0) > 8: return ""
        return "höher" if (sl.get("f0") or 0) > (getattr(STIMMEN, "_F0", {}).get(name) or 0) else "tiefer"

    def stimme_jetzt(self):
        """Wessen Stimme war der eben gehörte Satz? Name, oder None, wenn die Stimmerkennung ihn niemandem zuordnen konnte."""
        s = getattr(self, "stimme_satz", None)
        if s is not None: return s[0] if time.time() - s[1] < STIMME_FRISCH else None
        return self.stimme_person[0] if self.stimme_person[0] and time.time() - self.stimme_person[2] < STIMME_FRISCH else None

    def beleg_satz(self, stimme_name, kw, t_ende, dauer):
        """Nach jedem gehörten Satz: Lippenbewegung des Menschen im Bild und Richtung des Schalls festhalten (für sprecher_belegt)
        und beide Messungen an Sätzen mit erkannter Stimme bewähren lassen. stimme_name: wem die Stimmerkennung den Satz zuordnet."""
        if not hasattr(self, "beleg"): self.beleg = {"lippen": {"an": beleg_laden(), "n": 0, "ja": 0}, "zeilen": 0}
        b = self.beleg
        jetzt = time.time()
        bis = jetzt - max(0.0, time.monotonic() - t_ende) if t_ende else jetzt
        sicht = SEHEN.SICHT if SEHEN else {}
        g_ = sicht.get("gesicht"); person = sicht.get("person")
        frisch = bool(g_ and jetzt - g_.get("t", 0) < 3.0)
        allein = frisch and sicht.get("anzahl", 1) <= 1
        lb = SEHEN.lippen(bis - dauer - 0.3, bis + 0.3) if (SEHEN and frisch and hasattr(SEHEN, "lippen")) else None
        bewegt = None if lb is None else lb["anteil"] >= SEHEN.LIPPEN_ANTEIL
        v, pa = (kw["versatz_ms"], kw["passung"]) if kw else (None, 0.0)
        self.beleg_letzter = {"t": jetzt, "lippen": bewegt, "versatz": v, "passung": pa, "x": g_["x"] if frisch else None}
        if b["zeilen"] < 40 and (lb is not None or (v is not None and RICHTUNG and RICHTUNG.geeicht())):      # die ersten Sätze nach dem Start mit Zahlen ins Protokoll
            b["zeilen"] += 1
            seite = RICHTUNG.seite(v, pa) if (RICHTUNG and v is not None) else None
            print("  Wer spricht: " + (f"Lippen {'bewegt' if bewegt else 'still'} (Anteil {lb['anteil']:.2f}, Mittel {lb['mittel']:.3f}, {lb['n']} Bilder; "
                                      f"Mund {lb.get('mund', 0):.3f}, Nase {lb.get('nase', 0):.3f})" if lb else "Lippen: keine Aussage")
                  + (f"; Schall von {seite}" if seite else "") + f"; Stimme: {stimme_name or 'nicht erkannt'}, im Bild: {person or ('jemand' if frisch else 'niemand')}", flush=True)
        if not (stimme_name and allein and person == stimme_name): return        # bewähren nur an Sätzen, bei denen Stimme und Gesicht denselben Menschen zeigen
        r = lippen_takt(b["lippen"], bewegt)
        if r:
            ja, n = b["lippen"].get("probe", (0, 0))
            print(f"  Wer spricht: Lippenbewegung {'bewährt sich' if r == 'an' else 'bewährt sich nicht'} ({ja} von {n} Sätzen mit erkannter Stimme zeigten Bewegung)"
                  + (" – gilt ab jetzt als Beleg" if r == "an" else " – gilt nicht mehr als Beleg" if r == "aus" else " – misst weiter"), flush=True)
            E("info", f"Wer spricht: Lippenbewegung {'gilt jetzt als Beleg' if r == 'an' else 'gilt nicht (mehr) als Beleg'} ({ja} von {n})")
            if r in ("an", "aus"): beleg_merken(r == "an")
        if RICHTUNG and v is not None:
            e = RICHTUNG.paar(v, g_["x"], pa)
            if e == "geeicht":
                print(f"  Wer spricht: Richtung geeicht (Zusammenhang {RICHTUNG.eich['r']:+.2f} aus {RICHTUNG.eich['n']} Sätzen) – der Versatz der Mikrofone gilt ab jetzt als Beleg", flush=True)
                E("info", "Wer spricht: Richtung des Schalls ist geeicht und gilt als Beleg")
            elif e == "verworfen":
                print(f"  Wer spricht: Richtung nicht brauchbar (Zusammenhang {RICHTUNG.letzter['r']:+.2f} aus {RICHTUNG.letzter['n']} Sätzen, nötig {richtung.R_MIN}) – misst weiter", flush=True)

    def beleg_gegen(self, p):
        """Spricht ein Beleg dagegen, dass der eben gehörte Satz vom Menschen p im Bild kam? → Grund (Text) oder ""."""
        if not BELEG_AN: return ""
        l = getattr(self, "beleg_letzter", None)
        if not l or time.time() - l["t"] > 8: return ""
        if getattr(self, "beleg", {}).get("lippen", {}).get("an") and l["lippen"] is False: return "die Lippen haben sich nicht bewegt"
        if RICHTUNG and RICHTUNG.passt(l["versatz"], l["x"], l["passung"]) is False: return "der Satz kam von einer anderen Seite"
        return ""

    def schall_blick(self):
        """Niemand im Bild, aber die Richtung des Satzes ist bekannt: die Augen schauen dorthin (O-16)."""
        l = getattr(self, "beleg_letzter", None)
        if not (BELEG_AN and RICHTUNG and l and l["x"] is None and time.time() - l["t"] < 4): return None
        o = RICHTUNG.ort(l["versatz"], l["passung"])
        if o is None: return None
        gx = max(-0.9, min(0.9, (1 - 2 * o) * 0.9))            # wie sehen.py: Bild links = auf dem Display rechts
        if SEHEN is not None and getattr(SEHEN, "SPIEGELN", False): gx = -gx
        try: self.senden({"t": "gaze", "x": round(gx, 2), "y": 0.0})
        except Exception: pass
        return gx

    def stimme_fragen(self, text, t_ende=None):
        """„Wer spricht da?“, „Erkennst du die Stimme?“ (auch am Telefon): aus den Stimmen der letzten Sätze antworten. → True, wenn erledigt."""
        if not STIMME_FRAGE.search(text): return False
        if self.gast or not STIMMEN:
            self.sprechen("Stimmen erkenne ich gerade nicht.", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        art, nm = stimme_gehoert(getattr(self, "stimmen_verlauf", [])[:-1], time.time(), Momo.stimme_jetzt(self), STIMMEN.GLEICH)
        print(f"  Stimme auf Zuruf: {art or 'nichts gehört'}" + (f" ({nm})" if nm else "")); E("hoert", f"nach der Stimme gefragt: {nm or art or 'nichts gehört'}")
        satz, aus = {"sicher": (f"Das ist die Stimme von {nm}.", "freude"), "vielleicht": (f"Das klingt ein bisschen nach {nm}. Sicher bin ich nicht.", "nachdenklich"),
                     "fremd": ("Die Stimme kenne ich nicht.", "neugierig")}.get(art, ("Ich habe gerade keine andere Stimme gehört. Lass sie noch etwas sagen und frag mich dann nochmal.", "verwirrt"))
        self.sprechen(satz, auftakt=aus, mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def sprecher_belegt(self):
        """Darf der Satz, den Momo gerade gehört hat, dem Gesprächspartner zugerechnet werden (fürs Lernen)?
        Stimmerkennung den Satz jemandem zugeordnet, entscheidet sie, auch gegen das Gesicht im Bild. Ohne erkannte Stimme zählt das
        Gesicht nur, wenn dieser Mensch allein im Bild ist und Momo ansieht; sonst gilt der Partner noch PARTNER_HALTEN s (Kopf kurz
        weggedreht). Läuft ein Fernseher, zählt nur die Stimme."""
        p = self.gespraechspartner
        if not p: return False
        if self.fremde_stimme(p): return False       # die Tonhöhe passt nicht zu ihm: es sprach jemand anderes
        wer = Momo.stimme_jetzt(self)
        if wer and wer == p and mehrere_im_raum() and not stimme_deutlich():
            # Marc sagte „Ich bin Max“, die Stimme ging mit 0,55 (genau auf der Grenze) an Tom, daraus wurde
            # „Tom nennt seinen Namen Max“. Sind mehrere Menschen da, zählt die Stimme fürs Lernen nur deutlich über der Grenze.
            print(f"  Wer spricht: Stimme nur knapp {p} ({stimme_wert():.2f}) und mehrere Menschen im Raum: Satz nicht {p} zugerechnet", flush=True)
            return False
        if wer: return wer == p
        if kulisse(self): return False               # Fernseher oder Video läuft: nur die erkannte Stimme zählt
        if SEHEN is not None and SEHEN.SICHT.get("person") == p:
            blick = getattr(SEHEN, "schaut_an", None)
            if not (SEHEN.SICHT.get("anzahl", 1) <= 1 and (blick(6.0) if blick else True)): return False
            gegen = Momo.beleg_gegen(self, p)             # Lippen still oder Schall von einer anderen Seite: es sprach jemand anderes
            if gegen:
                print(f"  Wer spricht: Satz nicht {p} zugerechnet ({gegen})", flush=True); return False
            return True
        return time.monotonic() - getattr(self, "partner_t", -1e9) < PARTNER_HALTEN

    def __init__(self, a, koerper):
        self.k = koerper
        self.a_port, self.g, self.ant = koerper.a_port, koerper.g, koerper.ant
        self.hals = getattr(koerper, "hals", None)
        self.mem = Gedaechtnis(a.gast)
        self.rede_ausdruck, self.rede_geste, self.in_antwort = None, None, False   # Mimik/Geste startet mit dem ersten Ton
        self.rede_kopf = None                          # Kopf nicken/schütteln mit dem ersten Ton (kopf_geste)
        self.gegruesst = {}                           # Name → Zeit der letzten Begrüßung
        self.gruesse = gruesse_laden()                # letzte Grüße, auch von vor dem Neustart
        self.zustand = "wach"                         # wach | schlaeft (Leerlauf/aufmerksam/Gespräch ergeben sich)
        self.aktiv = time.monotonic()                 # letzte Person, Stimme, Berührung oder Antwort
        self.zl = threading.RLock()                   # Zustandswechsel
        self.frisch_wach = 0.0                        # wann zuletzt ganz aufgewacht (Begrüßung trotz Sperrzeit)
        self.muede = False
        self.naechster_leerlauf = 0.0
        self.stumm_modus = False                      # Stumm-Modus: Antworten nur als Text im Dashboard (stumm_setzen)
        self.letzte_suche = ("", 0.0)                 # (Suchanfrage, Zeit): für Folgefragen („such nochmal bei Google“)
        self.laune = 0.6                              # Stimmung 0…1: Streicheln, bekannte Menschen ↑, Ignorieren ↓
        self.stimme_person = (None, 0.0, 0.0)         # (Name, Ähnlichkeit, Zeit) aus der Stimmerkennung
        self.stimme_satz = None                       # (Name oder None, Zeit): wem die Stimmerkennung den eben gehörten Satz zugeordnet hat
        self.unterbrechen = unterbrechen_laden()                                                      # unterbrechen_takt
        self.dazw = unterbrechen_laden(DAZWISCHEN_DATEI)                                              # dazwischen_gehoert
        self.geraeusch = {"name": None, "name_t": -1e9, "gesagt": {}, "gefragt_t": -1e9, "gesehen_t": -1e9}      # geraeusch_takt
        self.geraeusch_ohr = None                                                                     # geraeusche.Ohr, gesetzt von geraeusch_faden
        self.waerme = {"heiss": False, "gesagt_t": -1e9, "mess_t": 0.0}                               # waerme_takt (Jetson)
        self.waerme_pi = {"heiss": False, "gesagt_t": -1e9}                                          # waerme_takt (Raspberry Pi)
        self.dunkel = {"hell_t": -1e9, "dunkel": False, "sagen": None, "seit": None, "gesagt_t": -1e9, "angesagt": False}      # dunkel_takt
        self.display = {"ping_t": 0.0, "pong_t": None, "weg": False, "sagen": None, "gesagt_t": -1e9}      # Überwachung des Displays (display_takt)
        self.blick_szene = None                       # was er zuletzt beim Zuschauen gesehen hat (Momo.zuschauen), nur im Arbeitsspeicher
        self.dran = None                              # Dranbleiben beim Bauen (dran_schritt), nur im Arbeitsspeicher
        self.zs_frage, self.zs_frage_t, self.zs_such = None, -1e9, []      # beim Zuschauen nicht verstanden (Nachfrage offen), letzte eigene Frage dazu, heute Nachgeschlagenes
        self.zs_bekannt, self.zs_fremd_t, self.zs_vor, self.zs_gemerkt = (None, -1e9), -1e9, None, []      # zuletzt bekanntes Gesicht, fremdes Gesicht, voriges Thema, heute Gemerktes
        self.zeig_t = -1e9                            # wann ihm zuletzt jemand etwas gezeigt hat (danach lernt er auch aus „Das ist ein Servo.“)
        self.blick_n, self.blick_t, self.blick_da_t = 0, -1e9, -1e9      # Musik leise auf Blick: wie oft ohne Befehl, wann zuletzt, wann zuletzt angesehen
        self.partner_stimme = []                      # [(Zeit, Abdruck)]: Stimme dessen, der Momo eben angesprochen hat (nur im Arbeitsspeicher)
        self.t_ton = None                             # Zeit des ersten Tons der laufenden Antwort
        self.bereit = threading.Event()               # gesetzt nach der Wach-Meldung: erst dann Begrüßungen
        self.gast = a.gast
        self.verlauf = []
        self.naechste_reaktion, self.geschmollt = 0.0, -1e9     # stumme Reaktionen / letztes Schmollen
        self.n_antwort = 0
        self.start_t, self.tat, self.zuletzt_gelernt = time.monotonic(), None, []      # Start; (was er zuletzt getan hat, Uhrzeit); Wiki-Nummern
        self.bockig_seit, self.laut_t, self.schmoll_n = 0.0, -1e9, 0      # bockig seit (0 = nicht); letzter Laut; Schmollen in Folge
        self.rede_sprache, self.sprache_fest, self.nachfrage_t = "de", False, -1e9     # Sprache der Antworten; auf Bitte gewählt?
        self.tv, self.tv_t = [], 0.0                  # (Uhrzeit, Satz) aus Fernseher/Video; Zeit der letzten Auswertung
        self.tiefschlaf = False                       # auf Zuruf eingeschlafen („Geh schlafen“)
        self.mitgehoert, self.gehoert_t = [], 0.0     # (Zeit, Person im Bild, Satz): gehört, ohne angesprochen zu sein
        self.ruhe_bis = 0.0                           # bis dahin still sein („Sei still“), nur „Momo“ weckt ihn
        self.medien_bis = 0.0                         # bis dahin läuft Fernseher/Video: nur mithören
        self.fremd_t = []                             # Zeitpunkte fremder Sätze, die nicht an ihn gingen
        self.unsicher = set()                         # unsicher gehörte Sätze im Verlauf: daraus wird nichts gelernt
        self.lern_versuch = 0.0
        self.eigen_t = -1e9                           # wann Momo zuletzt von sich aus etwas gesagt hat
        self.sprache, self.vi_geprueft = "de", False          # Sprache des letzten gehörten Satzes ("de" oder "vi")
        self.gelernt, self.lernt, self.gespraechspartner = set(), threading.Lock(), None    # Wiki: welche Sätze schon ausgewertet sind
        self.spricht = threading.Event()
        self.denkt = threading.Lock()                 # eine Antwort zur Zeit (Zuhören und eigene Fragen teilen sich das)
        self.letzte = 0.0                             # Zeit der letzten Antwort
        self.unbekannt_gefragt = -1e9                 # zuletzt eine unbekannte Person gefragt, wer sie ist
        self.letzte_mensch = -1e9                     # letzte Antwort auf einen Menschen (nicht auf eigene Anlässe)
        self.merken_frage = None                      # (Name, Zeit): Momo hat gefragt, ob er sich die Person merken darf
        self.angeknuepft = {}                         # Name → wann zuletzt an das letzte Gespräch angeknüpft
        self.gesagt = []                              # eigene Fragen, die er schon gestellt hat (nicht wiederholen)
        self.vorgestellt = None                       # (Name, Zeit): hat sich vorgestellt, war aber nicht zu sehen
        self.musik, self.tanz_figur = None, TANZ_FIGUREN[0]   # Musik-Spieler (musik.py, entsteht beim ersten Wunsch)
        self.gemerkt = None                           # (Name, Zeit, Ergebnis) der letzten Speicherung
        self.dialog = None                            # offene Rückfrage von Momo: {"art": musik_richtung | musik_wahl | termin_zeit, …, "t": Zeit}
        self.lektion = None                           # laufende Unterrichts-Stunde (unterrichten)
        self.vorfuehr = False                         # Vorführ-Modus (vorfuehr_setzen)
        self.gelesen = None                           # (Text, Sprache, Zeit): zuletzt Vorgelesenes
        self.dolmetsch = None                         # {"a": "de", "b": Sprache, "t": Zeit}: jeder Satz wird in die andere Sprache übersetzt
        self.nachlauf, self._muss_sagen = [], False   # Aufgaben aus Werkzeug-Aufrufen, die nach der Antwort laufen (Musik starten)
        self.alltag = alltag.Alltag(gast=a.gast) if alltag else None     # Timer, Wecker, Erinnerungen, Nachrichten, Listen
        self.ungefragt = 0                            # eigene Fragen ohne Antwort hintereinander
        self.stimme = None
        if not a.ohne_stimme:
            self.stimme_laden(a)
        koerper.beruehrt = self.beruehrt              # Touch-Meldungen ab jetzt an Momo

    def stimme_laden(self, a):
        """Stimme laden. Während des Ladens hält ein Helfer den Datei-Zwischenspeicher leer (die 1,7-GB-Modelldatei
        landet sonst im Seiten-Cache und fehlt der GPU). Passt sie nicht: Momo läuft ohne Stimme weiter, statt im
        10-s-Takt neu zu starten."""
        import stimme
        helfer = subprocess.Popen(["sudo", "-n", "/usr/local/bin/momo-cache-frei", "120"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self.stimme = stimme.Stimme(senden=self.senden, pegel=(self.ant.wippen if self.ant else None), ereignis=E,
                                        langsam=a.langsam, spricht=self.spricht)
            self.stimme.warten_auf_ruhe = self.ruhe_abwarten
            try:                                             # Lautstärke aus dem Dashboard, vor dem Einmessen; Änderungen gelten sofort
                self.stimme.pegel_db(einstellungen.wert("stimm_db", stimme.LAUT_DB), start=True)
                einstellungen.HAKEN["stimm_db"] = lambda v: self.stimme.pegel_db(v) if self.stimme is not None else None
            except Exception as e: print("  Stimme: Lautstärke aus den Einstellungen nicht gesetzt:", repr(e)[:100])
            # rechnet sie vor (sofort abspielbar) und misst die Lautstärke ein; die festen Sätze dauern beim ersten Start
            # einmalig etwa zwei Minuten, danach liegen sie im Zwischenspeicher (/opt/momo/stimme_cache)
            self.stimme.einmessen(FUELLER + FLOSKEL_FRAGE + FLOSKEL_SONST + FEST + sum(BERUEHRT.values(), []) + feste_saetze())
            try: self.stimme.fest_laden()                    # feste Sprachen (Englisch) vorladen: Wechsel ohne „Moment.“ (Soll S-L2)
            except Exception as e: print("  Stimme: feste Sprachen nicht vorgeladen:", repr(e)[:120])
        except Exception as e:
            erste = (str(e).splitlines() or [""])[0][:200]
            print(f"Stimme NICHT geladen ({e.__class__.__name__}): {erste}")
            E("info", f"Stimme nicht geladen: {erste}")
            self.stimme = None
            try:
                import gc, torch; gc.collect(); torch.cuda.empty_cache()
            except Exception:
                pass
        finally:
            helfer.terminate()

    def senden(self, d):
        if self.g.s: self.g.s.write((json.dumps(d, separators=(",", ":"), default=float) + "\n").encode())
        if d.get("t") == "face":                      # auch Ausdrücke aus stimme.py/_auftakt mitzählen (für Auffrischen
            self.g.zuletzt, self.g.t = d.get("expr", self.g.zuletzt), time.time()   # und damit zeige() nicht falsch auslässt)

    def _auftakt(self):
        """Genau beim ersten Ton (Rückruf aus stimme.py): Gesichtsausdruck und Antennen-Geste zusammen mit der Stimme."""
        self.t_ton = time.monotonic()
        aus, geste = self.rede_ausdruck or "spricht", self.rede_geste
        try:                                          # Geste, die das Gehirn gewählt hat (Werkzeug „geste“): Kopf, Arme, Antennen
            import gestik_anschluss
            gestik_ = gestik_anschluss.auftakt(self)
        except Exception as e: gestik_ = False; print("  Geste:", repr(e)[:80])
        if aus == "spricht": self.senden({"t": "face", "expr": "spricht", "fade": 150})
        else: self.k.roh(aus, immer=True); E("gesicht", aus)
        if self.ant and not gestik_:                  # Vorrang: bricht z. B. die Nachdenken-Geste (2,4 s) ab
            if geste: threading.Thread(target=self.ant.geste, args=(geste, True), daemon=True).start()
            elif aus != "spricht": self.ant.zu_ausdruck(aus, vorrang=True)
        kopf_, self.rede_kopf = getattr(self, "rede_kopf", None), None
        if kopf_ and getattr(self, "hals", None) and not gestik_:
            try:
                if self.hals.geste(kopf_): E("info", f"Kopf: {kopf_}")
            except Exception as e: print("  Hals: Geste nicht möglich:", repr(e)[:80])

    def zugestimmt(self):
        """Einwilligung fürs Gesicht: letzte Aussage des Menschen ist ein Ja (auf Momos Frage nach dem Merken)
        oder er bietet es selbst an („… du darfst dir mein Gesicht merken“). Ein Nein gewinnt immer."""
        mensch = [m["content"] for m in self.verlauf if m["role"] == "user" and not m["content"].startswith("(")]
        momo = [m["content"] for m in self.verlauf if m["role"] == "assistant"]
        if not mensch or NEIN.search(mensch[-1]) or not JA.search(mensch[-1]): return False
        return bool(re.search(r"merk", mensch[-1], re.I) or (momo and re.search(r"merk|wiedererkenn", momo[-1], re.I)))

    def werkzeug(self, name, args):
        if name in FAEHIGKEITEN:                          # Baustein aus faehigkeiten/ (Spiele, Kochbegleiter …)
            r = faehigkeiten.ausfuehren(FAEHIGKEITEN, name, self, args)
            self.erlebnis(erlebnis_aus_werkzeug(name, r))       # ein zu Ende gespieltes Spiel, ein fertiges Rezept: gemeinsam erlebt (N-2)
            E("info", f"Fähigkeit {name}"); return r or "Das hat nicht geklappt."
        if name == "gesicht" and args.get("ausdruck") in AUSDRUECKE:
            if self.in_antwort and self.stimme: self.rede_ausdruck = args["ausdruck"]   # zeigt sich mit dem ersten Ton
            else: self.g.zeige(args["ausdruck"], immer=True)
            return "ok"
        if name == "kennenlernen":
            if self.gast: return "Gäste-Modus: Du merkst dir keine Gesichter. Sag das freundlich."
            if not SEHEN: return "Deine Augen sind gerade aus."
            if self.gemerkt and time.time() - self.gemerkt[1] < 120:
                return self.gemerkt[2]                    # eben schon gespeichert (Namensweg in namen_fluss)
            if not self.zugestimmt():
                return "Noch keine Zustimmung. Frag zuerst, ob du dir Namen und Gesicht merken darfst, und warte auf ein Ja."
            r = SEHEN.kennenlernen(args.get("name", ""))
            if r.startswith("Gesicht von") and STIMMEN:
                r += STIMMEN.kennenlernen(SEHEN.SICHT.get("person") or args.get("name", ""))   # Stimme dazu (letzte Sätze)
            print("  ", r); E("merken", r)
            if r.startswith("Gesicht von"): self.gegruesst[SEHEN.SICHT.get("person") or ""] = time.time()
            return r
        if name == "vergessen":
            r = SEHEN.vergessen(args.get("name", "")) if SEHEN else "Deine Augen sind gerade aus."
            if STIMMEN: r += STIMMEN.vergessen(" ".join(args.get("name", "").split()).title())
            print("  ", r); E("merken", r); return r
        if name in ("grosshirn", "suchen"):
            schwarz = (SEHEN.namen() if SEHEN else []) + self.mem.personen() + [n for n, _ in (STIMMEN._BEKANNT if STIMMEN else [])]
            if name == "grosshirn":
                r, quelle = wissen.fragen(args.get("frage", ""), schwarz); E("werkzeug", f"großes Gehirn gefragt ({quelle or '–'})")
            elif name == "suchen" and (sw_ := selbst_wissen(args.get("anfrage", ""), getattr(self, "letzter_text", None))):     # Frage über ihn selbst
                print("  Suche ausgelassen: Frage über Momo selbst, Antwort aus momo_entstehung.md", flush=True); E("werkzeug", "Selbstwissen statt Suche")
                return sw_
            elif FERN.get("zuletzt"):                     # das große Gehirn hat selbst gesucht: Seiten lesen, es formuliert die Antwort
                r = zahlen_ausschreiben(wissen.suchen(args.get("anfrage", ""), schwarz, True, ereignis=E, platz=6000, frage=getattr(self, "letzter_text", None)))
                self.letzte_suche = (args.get("anfrage", ""), time.time()); self.tat = (f"Du hast im Internet gesucht nach: {args.get('anfrage', '')}", time.time())
                M("Internetsuche", "SearXNG auf dem Jetson → Bing, DuckDuckGo, Wikipedia, Seiten gelesen", "Internet")
            else:
                r = wissen.suchen(args.get("anfrage", ""), schwarz, bool(args.get("gruendlich")), ereignis=E, selbst=True)
            messen("wissen", werkzeug=name, ok=not r.startswith(("Dazu gibt es gerade keine Auskunft", "Die Internetsuche ist gerade")))
            return r
        if name == "geste":                           # ganze Geste (Kopf, Arme, Antennen, Gesicht) über gesten_dirigent
            import gestik_anschluss
            return gestik_anschluss.gehirn(self, args)
        if name == "bewegen":                         # einzelne Gelenke
            import gestik_anschluss
            return gestik_anschluss.bewegen_gehirn(self, args)
        if name == "antennen" and str(args.get("bewegung", "")).lower() in ("haengen", "hängen", "aufstellen"):
            ab = str(args.get("bewegung")).lower() != "aufstellen"
            if not self.ant: return "NICHT gemacht: Meine Antennen sind gerade nicht verbunden. Sag das ehrlich."
            E("werkzeug", "Antennen hängen lassen" if ab else "Antennen aufstellen")
            print(f"  Antennen: {'hängen lassen (bleiben unten, bis „aufstellen“)' if ab else 'aufstellen'}", flush=True)
            threading.Thread(target=(lambda: self.ant.halten(*ANT_AUS)) if ab else self.ant.loslassen, daemon=True).start()
            return "ok, hängen jetzt und bleiben unten" if ab else "ok, stehen wieder"
        if name == "antennen":
            E("werkzeug", "Antennen wackeln")
            if self.in_antwort and self.stimme and self.ant: self.rede_geste = "Freuen"; return "ok"
            if self.ant: threading.Thread(target=self.ant.geste, args=("Freuen",), daemon=True).start()
            else: threading.Thread(target=hoer.antennen_wackeln, args=(self.a_port,), daemon=True).start()
            return "ok"
        if name == "merken":
            # Fakten über einen Menschen nur, wenn Momo ihn kennt (Einwilligung beim Kennenlernen); der Name wird auf die gespeicherte
            pers = str(args.get("person", "?") or "?").strip()
            # am Gerät: aus dem verhörten „Let's see my bits.“ (als zu unsicher zum Lernen markiert) speicherte das große
            # Gehirn über dieses Werkzeug „Tom ist 47 Jahre alt“ und ersetzte damit den richtigen Eintrag. Die Sperre galt nur für lernen().
            letzter_ = next((v for v in reversed(self.verlauf) if v.get("role") == "user"), None)
            if letzter_ is not None and id(letzter_) in self.unsicher:
                r = "Nicht gespeichert: Den letzten Satz hast du nicht sicher genug verstanden. Sag nicht, dass du dir etwas gemerkt hast."
                print("  ", r, args.get("fakt", "")); E("merken", "Nicht gespeichert: Satz zu unsicher gehört"); return r
            if pers not in ("", "?", "Wissen"):
                kennt = self.bekannter(pers)
                if not kennt:
                    r = f"Nicht gespeichert: {pers} kenne ich noch nicht (erst kennenlernen und um Erlaubnis fragen)."; print("  ", r); E("merken", r); return r
                pers = kennt
                # am Gerät: „Tom nennt seinen Namen Max.“ kam über dieses Werkzeug ins Gedächtnis (der Filter vom 17.11.
                # galt nur für lernen()). Wer ein Bekannter ist, bestimmt das Kennenlernen, nicht ein Satz im Gespräch.
                if KOSENAME_TEXT.search(str(args.get("fakt", ""))):
                    r = "Nicht gespeichert: Momi ist nur ein Kosename für dich, dein Name bleibt Momo."; print("  ", r); E("merken", r); return r
                if name_behauptung("", str(args.get("fakt", ""))):
                    r = f"Nicht gespeichert: Namensangaben über {pers} übernimmst du nicht aus dem Gespräch (das könnte Veralbern sein)."
                    print("  ", r); E("merken", r); return r
            r = self.mem.merken(pers, args.get("fakt", "")); print("  ", r); E("merken", r); return r
        if name == "musik":
            if musik is None: return "Musik ist auf diesem Gerät nicht eingerichtet."
            akt = (args.get("aktion") or "spielen").lower()
            E("werkzeug", f"Musik: {akt}" + (f" „{args.get('wunsch')}“" if args.get("wunsch") else "") + (f" ({args.get('dienst')})" if args.get("dienst") else ""))
            if akt == "spielen":
                if self.stumm_modus: return "Im Stumm-Modus spielst du keine Musik. Sag das."
                q, dienst = " ".join((args.get("wunsch") or "").split()), (args.get("dienst") or "").lower()
                satz = "spiel " + q + (f" auf {dienst}" if dienst in ("youtube", "soundcloud") else " im radio" if dienst == "radio" else "")
                w = musik.wunsch(satz if (q or dienst) else "mach musik an") or {"art": "egal", "q": ""}
                self.nachlauf.append(lambda: self.musik_start(w, None, None, still=True))
                if w.get("offen"): return "Du fragst gleich von selbst nach der Musikrichtung. Sag jetzt nichts dazu."
                if w.get("liste"): return "Du suchst gleich Playlisten heraus und schlägst sie vor. Sag jetzt nur ganz kurz Bescheid."
                return "Die Musik wird gesucht und startet gleich; der Titel wird von selbst angesagt. Sag jetzt nur ganz kurz Bescheid."
            b = {"stopp": "aus", "stop": "aus", "aus": "aus"}.get(akt, akt)
            if b not in ("aus", "lauter", "leiser", "weiter", "zurueck", "nochmal"): return "Diese Aktion gibt es nicht."
            return "Erledigt. Ergebnis: " + self.musik_tun(b)[0]
        if name == "lautstaerke":
            st = (args.get("stufe") or "").lower()
            E("werkzeug", f"Lautstärke: {st}")
            if st == "stumm":
                self.nachlauf.append(lambda: self.stumm_setzen(True, "auf Bitte")); return "Erledigt: Ab der nächsten Antwort antwortest du nur noch als Text. Sag das kurz."
            if st == "ton_an":
                self.stumm_setzen(False, "auf Bitte")
                if self.stimme is not None: self.stimme.volumen = 1.0
                return "Erledigt: Du sprichst wieder laut."
            v = dict(LAUT_STUFEN).get(st)
            if v is None or self.stimme is None: return "Das geht gerade nicht."
            if getattr(self.stimme, "ton_fehler", None): return S_TON_FEHLT[0]
            self.stimme.volumen = v
            print(f"  Lautstärke der Stimme: {st} ({int(v * 100)} %)"); E("info", f"Lautstärke der Stimme: {st}")
            return f"Erledigt: Du sprichst jetzt {st}."
        if name in ("erinnern", "liste", "nachricht") and self.alltag is not None:
            if name == "erinnern":
                akt, art = (args.get("aktion") or "neu").lower(), (args.get("art") or "erinnerung").lower()
                if art not in ("timer", "wecker", "erinnerung"): art = "erinnerung"
                if akt == "zeigen": b = {"was": "termine_lesen", "art": args.get("art")}
                elif akt == "loeschen": b = {"was": "termin_weg", "art": args.get("art"), "alle": False}
                else:
                    t, jetzt = None, time.time()
                    try:
                        if args.get("in_minuten"): t = jetzt + float(args["in_minuten"]) * 60
                        elif args.get("uhrzeit"):
                            h, mi = (int(x) for x in re.findall(r"\d+", str(args["uhrzeit"]))[:2] + ([0] if len(re.findall(r"\d+", str(args["uhrzeit"]))) == 1 else []))
                            lt = time.localtime(jetzt)
                            t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + (1 if args.get("tag") == "morgen" else 0), h, mi, 0, 0, 0, -1))
                            if t <= jetzt and args.get("tag") != "morgen": t += 86400
                    except (ValueError, TypeError): t = None
                    if t is None or t <= jetzt: return "Es fehlt die Zeit. Frag den Menschen, wann."
                    b = {"was": art, "t": t, "s": int(t - jetzt), "text": str(args.get("text") or ""), "fuer": args.get("fuer") or None}
            elif name == "liste":
                b = {"was": "liste_" + (args.get("aktion") or "lesen"), "liste": args.get("liste") if args.get("liste") in alltag.LISTEN else "einkauf",
                     "eintraege": [str(x)[:80] for x in (args.get("eintraege") or [])][:12]}
            else:
                b = {"was": "nachricht", "an": str(args.get("an") or ""), "text": str(args.get("text") or "")}
            try: r = self.alltag_tun(b, streng=True)
            except Exception as e: print("  Alltag:", repr(e)[:160]); r = None
            E("werkzeug", f"{name}: {b['was']}")
            self._muss_sagen = True
            return "Ergebnis (sag es dem Menschen in einem kurzen Satz): " + zahlen_ausschreiben(r[0]) if r else "Das hat nicht geklappt."
        if name == "wo_ist":
            E("werkzeug", f"wo ist: {args.get('ding', '')}"); self._muss_sagen = True
            return self.wo_ist(args.get("ding", ""))
        if name == "ueberblick":
            E("werkzeug", "Tagesüberblick"); self._muss_sagen = True
            wer = next(iter(self.anwesend()), None) or self.kennt_wohl()
            if wer and wer != "?": self.nachlauf.append(lambda: self.ausrichten(wer))
            return "Antworte nur aus diesen Angaben, in höchstens vier kurzen Sätzen: " + zahlen_ausschreiben(self.ueberblick_text(wer))
        return "unbekanntes Werkzeug"

    # ------------------------------------------------------------------ Musik und Tanzen
    def musik_an(self):
        return bool(self.musik and self.musik.laeuft)

    def _musik_ton(self, an):
        """Ton der Musik an/aus: solange sie läuft, hört Momo nur auf seinen Namen (sonst versteht er Liedtexte als Sätze)."""
        if hasattr(hoer, "WECK"): hoer.WECK["nur_ruf"] = bool(an)

    def _musik_ende(self, grund):
        tanz_koerper_ende()
        def weiter():
            m = self.musik
            if grund == "ende" and m and m.art != "radio" and len(m.liste) > 1 and m.pos + 1 < len(m.liste): m.weiter(); return
            if grund == "ende" and m and len(m.liste) > 1 and m.art != "radio": E("musik", "Liste zu Ende")
            if grund == "fehler" and m and len(m.liste) > 1 and getattr(self, "musik_fehl", 0) < min(3, len(m.liste) - 1):
                self.musik_fehl = getattr(self, "musik_fehl", 0) + 1
                name = m.liste[(m.pos + 1) % len(m.liste)][0]
                print(f"  Musik: {m.titel} gibt keinen Ton, nächster Versuch: {name}"); E("musik", f"{m.titel} gibt keinen Ton, nächster Versuch: {name}")
                m.weiter(); return                             # angesagt wird erst, wenn Ton da ist (_musik_bereit)
            self._musik_ton(False); self.g.zeige("neutral")
            if grund == "ffmpeg":                             # kein Abspieler auf dem Gerät: nicht Sender für Sender durchprobieren
                self.sprechen(S_MUSIK_FFMPEG[0], auftakt="verlegen"); return
            if grund == "fehler": self.sprechen(wahl(S_MUSIK_KAPUTT), auftakt="verwirrt")
        threading.Thread(target=weiter, daemon=True).start()

    def tanz_schlag(self, i, periode, sicher=1.0):
        """Auf jedem Schlag der Musik: Antennen fahren die nächste Stellung der Tanzfigur an, alle 16 Schläge neue Figur
        und neues Gesicht. Sehr schnelle Musik: jeder zweite Schlag. Spricht er gerade, steht er still."""
        if self.spricht.is_set(): return
        if tanz_pausiert(): return                        # „hör auf zu tanzen“
        if i % 16 == 0:
            self.tanz_figur = random.choice(TANZ_FIGUREN)
            self.aktiv = time.monotonic()                     # Tanzen hält ihn wach
        if i % TANZ_GESICHT_SCHLAEGE == 0:
            g_ = [x for x in TANZ_GESICHTER if x in AUSDRUECKE]
            if g_: self.g.zeige(g_[(i // TANZ_GESICHT_SCHLAEGE) % len(g_)], immer=True)
        if periode < TANZ_SCHNELL:
            if i % 2: return
            i, periode = i // 2, periode * 2
        if self.ant: self.ant.tanzschritt(self.tanz_figur, i, periode)
        tanz_koerper(i, periode, getattr(self, "tanz_quelle", "gehirn"))

    def raum_schlag(self, i, periode):
        """Musik im Raum: Antennen wippen mit (Tanzfigur, kein Gesichtswechsel auf jedem 16. Schlag, nur einmal Freude)."""
        if self.spricht.is_set() or self.musik_an() or tanz_pausiert(): return
        if i % 16 == 0:
            self.raum_figur = random.choice(TANZ_FIGUREN); self.aktiv = time.monotonic()      # Mitwippen hält ihn wach
            if i == 0: self.g.zeige("freude", immer=True)
        if periode < TANZ_SCHNELL:
            if i % 2: return
            i, periode = i // 2, periode * 2
        if self.ant: self.ant.tanzschritt(getattr(self, "raum_figur", TANZ_FIGUREN[0]), i, periode)
        tanz_koerper(i, periode, "gehirn")            # Musik im Raum: Momo entscheidet selbst (nur wach und im Stand)

    def tanz_ohne_musik(self, schlaege=16, periode=0.5):
        def lauf():
            self.tanz_quelle = "sprache"                  # „tanz mal“: Bitte eines Menschen (Arme nur im Stand, beim Gehen nur Kopf)
            tanz_wieder()
            try:
                for i in range(schlaege):
                    if tanz_pausiert(): break                 # „hör auf zu tanzen“
                    self.tanz_schlag(i, periode); time.sleep(periode)
            finally: self.tanz_quelle = "gehirn"
            if self.ant: self.ant.haltung(*self.ant.ruhe)
        threading.Thread(target=lauf, daemon=True).start()

    dialog = dolmetsch = alltag = None                # Vorgabe für alle Momos (auch die ohne Körper in den Prüfungen)
    _muss_sagen = False

    def _musik_obj(self):
        if self.musik is None:
            self.musik = musik.Musik(stimme=self.stimme, spricht=self.spricht, ereignis=E, beat=self.tanz_schlag,
                                     spielt=self._musik_ton, ende=self._musik_ende, bereit=self._musik_bereit)
        return self.musik

    def _musik_bereit(self, titel):
        """Rückruf aus musik.py: der erste Ton des Titels ist da. Erst jetzt sagt Momo ihn an (Soll S-M6; sagte er
        „Hier kommt …“ und dann kam nichts). Die Musik wartet, bis er ausgeredet hat."""
        self.musik_fehl = 0
        m = self.musik
        if getattr(self, "ratespiel", None):                 # Musik-Ratespiel (faehigkeiten/musikraten.py): das Stück wird nicht verraten
            E("musik", "spielt ein Stück für das Ratespiel"); return
        E("musik", f"spielt: {titel}" + (f" (Titel {m.pos + 1} von {len(m.liste)})" if m and len(m.liste) > 1 and getattr(m, "liste_name", "") else ""))
        wer = self.musik_wer()
        if wer and m and len(m.liste) > 1 and titel.lower() in self.alltag.musik_abgelehnt(wer) and getattr(self, "musik_uebersprungen", 0) < 5:
            self.musik_uebersprungen = getattr(self, "musik_uebersprungen", 0) + 1
            print(f"  Musik: {titel} mag {wer} nicht, übersprungen"); E("musik", f"übersprungen ({wer} mag es nicht): {titel}")
            threading.Thread(target=lambda: m.weiter(rundum=m.art == "radio"), daemon=True).start(); return
        self.musik_uebersprungen = 0
        if not MUSIK_ANSAGE or self.stumm_modus: return
        sp_t = titel_sprache(titel)
        if sp_t != "de" and (sp_t in SYSTEM_SPRACHE or (sp_t == "vi" and self.kann_vi())) and self.stimme is not None:
            self.sprechen(wahl(S_MUSIK_AN_KOPF), auftakt="freude", merken=False, woertlich=True)      # deutscher Auftakt, der Name in seiner Sprache (S-L5)
            self.sag_in(musik.sprechbar(titel), sp_t)
        else:
            self.sprechen(wahl(S_MUSIK_AN).format(t=musik.sprechbar(titel)), auftakt="freude", merken=False, woertlich=True)

    def musik_wer(self):
        """Für wen die Musik gerade läuft: der Mensch, den Momo vor sich hat (Gesicht oder Stimme). Im Gäste-Modus niemand."""
        if self.gast or not self.alltag: return None
        wer = next(iter(self.anwesend()), None) or self.kennt_wohl()
        return wer if wer and wer != "?" else None

    def geschmack_merken(self, art, name, dienst="", adresse="", gut=0, wer=None):
        """Wunsch oder Urteil dem Menschen zuordnen und im Gedächtnis (Steckbrief) nachführen."""
        wer = wer or self.musik_wer()
        if not wer or not name or (art in ("richtung", "titel") and name == musik.STANDARD): return None
        if not self.alltag.musik_merken(wer, art, name, dienst, adresse, gut): return None
        self.musik_kontext = (art, name, dienst, adresse)
        top = [x["name"] for x in self.alltag.musik_von(wer, 3)]
        nicht = sorted(self.alltag.musik_abgelehnt(wer))[:3]
        satz = (f"{wer} hört gern: {_aufzaehlen(top)}." if top else "") + (f" {wer} mag nicht: {_aufzaehlen(nicht)}." if nicht else "")
        if satz.strip() and satz != getattr(self, "_geschmack_satz", {}).get(wer):
            self._geschmack_satz = dict(getattr(self, "_geschmack_satz", {}), **{wer: satz})
            try: self.mem.wiki.lernen("Musikgeschmack", satz.strip(), art="person", ueber=[wer], von=wer, sicher=1.0)
            except Exception as e: print("  Musikgeschmack:", repr(e)[:100])
        print(f"  Musikgeschmack ({wer}): {'gefällt' if gut > 0 else 'gefällt nicht' if gut < 0 else 'gewünscht'}: {name} ({art})"); E("merken", f"Musikgeschmack {wer}: " + ("mag " if gut > 0 else "mag nicht " if gut < 0 else "wünscht sich ") + name)
        return wer

    def musik_urteil(self, text, t_ende=None):
        """„Das gefällt mir“ / „Das mag ich nicht“ / „Was läuft da gerade?“, während Momo Musik spielt. → True, wenn erledigt."""
        if musik is None or not self.musik_an() or len(text.split()) > 9: return False
        m = self.musik
        if getattr(self, "ratespiel", None):                 # Musik-Ratespiel: der Titel wird nicht verraten, das Urteil nicht gemerkt
            if not MUSIK_WAS.search(text): return False
            self.sprechen(S_RATESPIEL_GEHEIM, mensch=text, t_ende=t_ende, woertlich=True); return True
        if MUSIK_WAS.search(text):
            satz = f"Das ist {musik.sprechbar(m.titel)}." + (f" Titel {m.pos + 1} von {len(m.liste)}" + (f" aus der Playlist {' '.join(musik.sprechbar(m.liste_name).split()[:6])}" if getattr(m, "liste_name", "") else "") + "."
                                                           if len(m.liste) > 1 and getattr(m, "liste_name", "") else " Das ist ein Radiosender." if m.art == "radio" else "")
            self.sprechen(zahlen_ausschreiben(satz), mensch=text, t_ende=t_ende, woertlich=True); return True
        schlecht = bool(MUSIK_SCHLECHT.search(text))
        if not schlecht and not MUSIK_GUT.search(text): return False
        wer = self.musik_wer()
        art = "radio" if m.art == "radio" else "titel"
        if not wer:
            if schlecht: self.sprechen(self.musik_tun("weiter")[0], mensch=text, t_ende=t_ende, woertlich=True); return True
            self.sprechen("Schön. Merken kann ich mir das nur für Menschen, die ich kenne.", mensch=text, t_ende=t_ende, woertlich=True); return True
        self.geschmack_merken(art, m.titel, gut=-1 if schlecht else 1, wer=wer)
        if not schlecht and getattr(m, "liste_name", "") and getattr(self, "musik_liste_adresse", ""):          # die Playlist dazu gleich mit
            self.alltag.musik_merken(wer, "liste", m.liste_name, m.art, self.musik_liste_adresse, gut=1)
        if schlecht:
            self.sprechen(f"Okay {wer}, das spiele ich dir nicht mehr.", mensch=text, t_ende=t_ende, woertlich=True)
            if len(m.liste) > 1: self.musik_tun("weiter")
            else: self.musik_tun("aus")
        else:
            self.sprechen(f"Merk ich mir, {wer}: Das gefällt dir.", auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def musik_liebling(self, text=None, t_ende=None, ausdruecklich=False):
        """„Spiel Musik“ ohne Wunsch von jemandem, dessen Geschmack Momo kennt: gleich das Passende spielen.
        ausdruecklich („spiel meine Musik“): kennt er den Geschmack noch nicht, fragt er nach der Richtung. → True, wenn erledigt."""
        wer = self.musik_wer()
        l = self.alltag.musik_von(wer, 3) if wer else []
        if not l:
            if not ausdruecklich: return False
            self.dialog = {"art": "musik_richtung", "dienst": "radio", "t": time.monotonic()}
            self.sprechen("Ich weiß noch nicht, was du gern hörst. Welche Musikrichtung soll es sein?" if wer else "Das merke ich mir nur für Menschen, die ich kenne. Welche Musikrichtung soll es sein?",
                          auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
            if self.dialog: self.dialog["t"] = time.monotonic()
            return True
        e = l[0] if len(l) == 1 or random.random() < 0.7 else random.choice(l[1:])          # meist das Liebste, manchmal etwas anderes Gemochtes
        print(f"  Musik: für {wer} nach seinem Geschmack: {e['name']} ({e['art']}, {e['n']}-mal gewünscht, Urteil {e['gut']:+d})"); E("musik", f"für {wer} nach Geschmack: {e['name']}")
        self.sprechen(f"Für dich, {wer}: {' '.join(musik.sprechbar(e['name']).split()[:8])}.", auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True)
        if e["art"] == "liste" and e.get("adresse"):
            self.musik_waehlen((e["name"], e["adresse"], "liste", 0), still=True)
        elif e["art"] == "richtung" and e.get("dienst") in ("youtube", "soundcloud"):
            self.musik_vorschlagen(e["name"], e["dienst"], gleich=True)
        elif e["art"] == "richtung":
            self.musik_start(musik.wunsch("spiel " + e["name"]) or {"art": "radio", "q": e["name"], "tag": True}, still=True, merken=False)
        elif e["art"] == "radio":
            self.musik_start({"art": "radio", "q": e["name"], "tag": False}, still=True, merken=False)
        else:
            self.musik_start({"art": "titel", "q": e["name"], **({"dienst": e["dienst"]} if e.get("dienst") in ("youtube", "soundcloud") else {})}, still=True, merken=False)
        return True

    def musik_tun(self, b):
        """Musik-Befehl ausführen (aus | lauter | leiser | weiter | zurueck | nochmal). → (Satz, Ausdruck)"""
        m = self._musik_obj()
        self.musik_gespraech_t = -1e9                    # ein Musik-Befehl ist kein Gespräch: danach nicht 10 s leise (sonst wirkt „lauter“ nicht)
        if b == "aus":
            war = m.stopp(); self._musik_ton(False)
            if self.dialog and self.dialog["art"].startswith("musik"): self.dialog = None
            if war: E("musik", "aus")
            return wahl(S_MUSIK_AUS if war else S_MUSIK_NIX), None
        if b in ("lauter", "leiser"):
            m.lauter(1.4 if b == "lauter" else 1 / 1.4); E("musik", f"{b} (Pegel {m.pegel:.2f})")
            return f"Okay, {b}.", None
        if not m.liste or not m.laeuft: return S_MUSIK_NIX[0], None
        if b == "weiter":
            if m.weiter(rundum=m.art == "radio" or len(m.liste) == 1) is None:
                E("musik", "weiter: schon der letzte Titel der Liste"); return "Das ist schon der letzte Titel der Liste.", None
            E("musik", f"weiter → {m.titel}"); return "Okay, weiter.", None
        if b == "zurueck":
            if m.pos == 0:
                m.nochmal(); E("musik", "zurück: schon der erste Titel, von vorn"); return "Das ist der erste Titel. Ich spiele ihn von vorn.", None
            m.zurueck(); E("musik", f"zurück → {m.titel}"); return "Okay, zurück.", None
        if b == "nochmal":
            m.nochmal(); E("musik", f"nochmal → {m.titel}"); return "Okay, nochmal von vorn.", None
        return S_MUSIK_NIX[0], None

    def musik_befehl(self, text, t_ende=None):
        """Musik an/aus/lauter/leiser/weiter/zurück und Tanzen, fest im Programm. → True, wenn der Satz ein solcher Befehl war."""
        if musik is None: return False
        b = musik.befehl(text, self.musik_an())
        if not b: return False
        print(f"  Musik-Befehl: {b}")
        self._musik_obj()
        if b == "tanz":
            if self.musik_an():
                try:
                    import gestik_anschluss
                    pausiert_ = gestik_anschluss.tanz_pausiert(); gestik_anschluss.tanz_wieder()
                except Exception: pausiert_ = False
                self.sprechen(wahl(S_TANZ if pausiert_ else S_TANZ_SCHON), auftakt="freude" if pausiert_ else "lachen", mensch=text, t_ende=t_ende)
            else:
                self.sprechen(wahl(S_TANZ), auftakt="freude", mensch=text, t_ende=t_ende); self.tanz_ohne_musik()
            return True
        if b != "an":
            satz, auftakt = self.musik_tun(b)
            self.sprechen(satz, auftakt=auftakt, mensch=text, t_ende=t_ende, woertlich=True); return True
        w = musik.wunsch(text) or {"art": "egal", "q": ""}
        # „Spiel meine Musik“, „spiel was für mich“: nur wenn sonst kein Wunsch im Satz steht („Spiel Jazz für mich“ bleibt Jazz)
        mein = bool(MUSIK_MEINE.search(text)) and not w.get("dienst") and (w["art"] == "egal" or (w["art"] == "titel" and bool(
            re.fullmatch(r"(meine?[rsn]?|unsere?[rsn]?|lieblings\w*|musik|lieder|songs?|playlist|mich|mir|gefällt|gern|gerne|höre?|mag|immer|\W)+", w["q"], re.I))))
        if (mein or w["art"] == "egal") and not self.stumm_modus and self.alltag and self.musik_liebling(text, t_ende, ausdruecklich=mein): return True
        self.musik_start(w, text, t_ende)
        return True

    def musik_start(self, w, text=None, t_ende=None, still=False, merken=True):
        """Einen Musik-Wunsch (musik.wunsch) erfüllen. Nur der Dienst genannt („mach YouTube an“): nach der Richtung fragen.
        Eine Richtung auf einem Dienst („Jazz auf YouTube“): Playlisten vorschlagen. Titel, Künstler, Radio: gleich spielen.
        still=True: der Satz „Moment, ich such das raus“ entfällt (das große Gehirn hat schon etwas gesagt)."""
        if self.stumm_modus:                                  # Stumm-Modus: aus dem Lautsprecher kommt nichts, auch keine Musik
            self.sprechen("Im Stumm-Modus spiele ich keine Musik. Schalt ihn aus oder schreib „sprich laut“.", mensch=text, t_ende=t_ende, woertlich=True); return
        self.ratespiel = None                                 # ein normaler Musikwunsch: wieder mit Ansage
        self._musik_obj()
        if w["art"] == "titel" and not self.gast:             # Namen aus dem eigenen Umfeld gehen nicht ins Internet
            for nm in set((SEHEN.namen() if SEHEN else []) + self.mem.personen()):
                if nm and nm != "?": w["q"] = " ".join(re.sub(rf"\b{re.escape(nm)}\b", " ", w["q"], flags=re.I).split())
            if not w["q"]: w["q"] = musik.STANDARD
        if w.get("offen"):
            self.dialog = {"art": "musik_richtung", "dienst": w["dienst"], "t": time.monotonic()}
            print(f"  Musik: nur der Dienst genannt ({w['dienst']}), fragt nach der Richtung"); E("musik", f"nur der Dienst genannt ({w['dienst']}): fragt nach der Musikrichtung")
            self.sprechen(S_MUSIK_RICHTUNG[0], auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
            if self.dialog: self.dialog["t"] = time.monotonic()
            self.musik_frist(self.dialog)
            return
        if w.get("liste"):
            self.musik_vorschlagen(w["q"], w["dienst"], text, t_ende); return
        if not still: self.sprechen(wahl(S_MUSIK_SUCHE), mensch=text, t_ende=t_ende)
        t0 = time.monotonic()
        try: liste = musik.finden(w)
        except Exception as e: print("  Musik:", repr(e)[:120]); liste = []
        M("Musik suchen", {"radio": "radio-browser.info", "titel": f"yt-dlp ({musik.QUELLE})"}.get(liste[0][2] if liste else w["art"], "eigene Dateien"),
          "Jetson" if (liste and liste[0][2] == "lokal") else "Internet")
        E("musik", f"gesucht: {w['q'] or 'irgendwas'} ({w['art']}) → " + (f"{liste[0][0]} ({liste[0][2]})" if liste else "nichts gefunden"))
        print(f"  Musik gesucht ({w['art']}: {w['q'] or '–'}): {len(liste)} gefunden in {time.monotonic() - t0:.1f} s")
        if not liste:
            self.sprechen(wahl(S_MUSIK_FEHLT), auftakt="verlegen"); return
        self.musik_fehl = 0
        self.musik.liste_name = ""; self.musik_liste_adresse = ""
        if merken and self.alltag and w["art"] != "egal" and w.get("q"):     # der Wunsch gehört dem, der ihn hatte
            self.geschmack_merken("richtung" if w["art"] == "radio" and w.get("tag") else "radio" if w["art"] == "radio" else "titel", w["q"], w.get("dienst") or ("radio" if w["art"] == "radio" else ""))
        self.musik.start(liste)                               # die Ansage kommt, sobald Ton da ist (_musik_bereit)
        self.tat = (f"Du spielst gerade Musik: {musik.sprechbar(liste[0][0])}", time.time())

    def musik_vorschlagen(self, q, dienst, text=None, t_ende=None, funde=None, ab=0, gleich=False):
        """Zu einer Musikrichtung Playlisten suchen, bis zu drei vorlesen und fragen, welche (/12:52: „gezielt nach
        Playlisten suchen, sauber vorlesen und vorschlagen“). funde/ab: die nächsten drei aus einer früheren Suche."""
        if dienst not in ("youtube", "soundcloud"):           # Richtung ohne Dienst (aus „meine Musik“): Radio mit dieser Richtung
            self.musik_start(musik.wunsch("spiel " + q) or {"art": "radio", "q": q, "tag": True}, text, t_ende); return
        if funde is None:
            if not gleich: self.sprechen(S_MUSIK_LISTEN[0], mensch=text, t_ende=t_ende, woertlich=True); text = None
            if self.alltag and not gleich: self.geschmack_merken("richtung", q, dienst)
            try: funde = musik.playlisten(q, dienst, 9)
            except Exception as e: print("  Musik:", repr(e)[:120]); funde = []
            M("Musik suchen", f"yt-dlp ({dienst}, Playlisten)", "Internet")
            if not funde:                                     # keine Playlist gefunden: wenigstens ein Stück dazu spielen
                print(f"  Musik: keine Playlisten zu {q!r} auf {dienst}, sucht einen Titel"); E("musik", f"keine Playlisten zu „{q}“ auf {dienst}: sucht einen Titel")
                self.musik_start({"art": "titel", "q": q, "dienst": dienst}, None, None, still=True); return
        zeigen = funde[ab:ab + 3]
        if len(funde) == 1 or gleich:
            self.musik_waehlen(funde[0], still=gleich, weitere=funde); return
        wort = "Playlisten" if zeigen[0][2] == "liste" else "Mixe"
        namen = [" ".join(musik.sprechbar(f[0]).split()[:8]) for f in zeigen]
        satz = (f"Ich habe {['', 'eine', 'zwei', 'drei'][len(zeigen)]} {wort} gefunden. " if ab == 0 else "Dann diese. ") \
               + " ".join(f"{ORDNUNG[i]}: {n}." for i, n in enumerate(namen)) + " Welche soll ich spielen?"
        self.dialog = {"art": "musik_wahl", "funde": funde, "ab": ab, "q": q, "dienst": dienst, "t": time.monotonic()}
        print(f"  Musik: Vorschläge zu {q!r} ({dienst}): " + " | ".join(f[0] for f in zeigen)); E("musik", f"Vorschläge zu „{q}“ ({dienst}): " + " | ".join(namen))
        self.sprechen(satz, auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
        if self.dialog: self.dialog["t"] = time.monotonic()   # die Frist läuft ab dem Ende der Ansage
        self.musik_frist(self.dialog)

    def musik_frist(self, d):
        """Auf eine Musik-Rückfrage (Richtung, welche Playlist) kommt MUSIK_WARTEN lang keine verständliche Antwort: Momo entscheidet
        selbst, damit Musik läuft. Richtung: irgendwas vom genannten Dienst; Auswahl: der erste Vorschlag. „Nein“ bricht wie bisher ab.
        Wartet, solange Momo spricht oder denkt; eine Bitte um Wiederholung setzt die Frist neu (d["t"])."""
        if not d or MUSIK_WARTEN <= 0: return
        def lauf():
            while True:
                time.sleep(min(1.0, MUSIK_WARTEN / 4))
                if self.dialog is not d: return                # beantwortet, abgebrochen oder eine neue Rückfrage
                if time.monotonic() - d["t"] < MUSIK_WARTEN or self.spricht.is_set() or self.denkt.locked(): continue
                break
            self.dialog = None
            try:
                if d["art"] == "musik_richtung":
                    print(f"  Musik: keine verständliche Antwort auf die Frage nach der Richtung in {MUSIK_WARTEN:.0f} s, Momo sucht selbst etwas aus ({d['dienst']})")
                    E("musik", "keine Antwort auf die Frage nach der Richtung: Momo sucht selbst etwas aus")
                    self.musik_vorschlagen(musik.STANDARD, d["dienst"], gleich=True)
                else:
                    print(f"  Musik: keine verständliche Auswahl in {MUSIK_WARTEN:.0f} s, Momo nimmt den ersten Vorschlag")
                    E("musik", "keine Auswahl: Momo nimmt den ersten Vorschlag")
                    self.musik_waehlen(d["funde"][d["ab"]], weitere=d["funde"])
            except Exception as e:
                print("  Musik (selbst entschieden):", repr(e)[:120])
        threading.Thread(target=lauf, daemon=True).start()

    def musik_waehlen(self, fund, text=None, t_ende=None, still=False, weitere=None):
        """weitere: die anderen Funde derselben Suche. Ist der gewählte ein einzelner Titel oder Mix, kommen sie danach der Reihe nach
       ."""
        self.dialog = None
        name = " ".join(musik.sprechbar(fund[0]).split()[:8])
        print(f"  Musik: gewählt: {fund[0]}"); E("musik", f"gewählt: {name}")
        if not still: self.sprechen(f"Okay, {name}.", mensch=text, t_ende=t_ende, woertlich=True)
        try: liste = musik.eintraege(fund[1]) if fund[2] == "liste" else [(fund[0], fund[1], "titel")] + [(f[0], f[1], "titel") for f in (weitere or []) if f[2] != "liste" and f[1] != fund[1]]
        except Exception as e: print("  Musik:", repr(e)[:120]); liste = []
        if not liste:
            E("musik", "Liste lässt sich nicht öffnen"); self.sprechen("Die Liste lässt sich gerade nicht öffnen.", auftakt="verlegen", woertlich=True); return
        self._musik_obj(); self.musik_fehl = 0
        self.musik.liste_name = fund[0] if fund[2] == "liste" else ""
        self.musik_liste_adresse = fund[1] if fund[2] == "liste" else ""
        if self.alltag and not still: self.geschmack_merken("liste" if fund[2] == "liste" else "titel", fund[0], "youtube" if "youtu" in fund[1] else "soundcloud" if "soundcloud" in fund[1] else "", fund[1] if fund[2] == "liste" else "")
        if fund[2] == "liste": print(f"  Musik: Playlist „{fund[0]}“ mit {len(liste)} Titeln"); E("musik", f"Playlist mit {len(liste)} Titeln")
        self.musik.start(liste)
        self.tat = (f"Du spielst gerade Musik: {name}", time.time())

    # ------------------------------------------------------------------ offene Rückfragen
    def hoertest(self, leise=False):
        """Der Mensch spricht den Test-Satz (leise=True: leise); Auswertung je Mikrofon-Kanal (siehe HOERTEST). Läuft in einem eigenen Faden."""
        if time.monotonic() < getattr(self, "hoertest_bis", 0.0): return
        ring = getattr(hoer, "MIKRO", {}).get("ring")
        if ring is None or getattr(hoer, "KANAELE", 1) != 2:
            self.sprechen("Der Hörtest geht hier nicht: Ich nehme nur einen Mikrofon-Kanal auf.", woertlich=True); return
        self.hoertest_bis = time.monotonic() + 60          # solange antwortet er nicht auf das, was er hört
        try:
            print(f"  Hörtest{' leise' if leise else ''}: Start", flush=True); E("info", "Hörtest läuft" + (" (leise)" if leise else ""))
            self.sprechen((S_HOERTEST_LEISE if leise else S_HOERTEST)[0], auftakt="neugierig", merken=False, woertlich=True)
            while self.spricht.is_set(): time.sleep(0.05)
            time.sleep(0.4); t0 = time.monotonic()         # Nachhall seiner Stimme abwarten
            time.sleep(HOERTEST_S)
            ton = b"".join(d for t, d in list(ring) if t >= t0)
            if len(ton) < 16000 * 4 * 3:
                print("  Hörtest: zu wenig Ton aufgenommen", flush=True); self.sprechen("Der Hörtest hat keinen Ton bekommen.", woertlich=True); return
            import numpy as np
            a = np.frombuffer(ton[:len(ton) // 4 * 4], np.int16).reshape(-1, 2).astype(np.float32)
            gleich = float(np.corrcoef(a[:, 0], a[:, 1])[0, 1]) if a[:, 0].std() > 0 and a[:, 1].std() > 0 else 0.0
            print(f"  Hörtest ({len(ton) / 4 / 16000:.1f} s, Satz „{HOERTEST_SATZ}“): Gleichlauf der beiden Kanäle {gleich:.2f} (1 = gleich, 0 = verschieden, −1 = gegenphasig)", flush=True)
            werte = []
            with _hv["sperre"]:
                alt_l = dict(hoer.LETZTE)
                try:
                    for k in ("0", "1", "mittel"):
                        w = hoertest_messen(ton, k)
                        try:
                            hoer._anfrage(hoer.ein_kanal(ton, k), "de")
                            w["text"], w["logprob"] = (hoer.LETZTE.get("text") or "").strip(), hoer.LETZTE.get("logprob") if hoer.LETZTE.get("logprob") is not None else -9.0
                        except Exception as e:
                            w["text"], w["logprob"] = f"(Whisper-Fehler {type(e).__name__})", -9.0
                        w["woerter"], w["von"] = hoertest_woerter(w["text"])
                        werte.append(w)
                        print(f"  Hörtest {'beide gemischt' if k == 'mittel' else 'Kanal ' + k}: Sprache {w['sprache_db']:.0f} dB, Ruhe {w['ruhe_db']:.0f} dB (Abstand {w['abstand_db']:.0f} dB), Spitze {w['spitze']:.2f}; "
                              f"Sprach-Erkennung höchstens {w['vad_max']:.2f}, {w['vad_03_s']:.1f} s über 0,3, {w['vad_05_s']:.1f} s über 0,5; "
                              f"Whisper: „{w['text'][:90]}“ (Sicherheit {w['logprob']:.2f}), {w['woerter']} von {w['von']} Wörtern", flush=True)
                        w["haengt"] = hoertest_haengt(w)
                        print(f"  Hörtest{' leise' if leise else ''} {'beide gemischt' if k == 'mittel' else 'Kanal ' + k}: Satzpegel {w['pegel']:.0f} dB; Satzbeginn "
                              f"{'ja' if w['beginnt'] else 'nein' if w['beginnt'] is False else '?'}; ohne „Momo“: " + (f"bliebe hängen – {w['haengt']}" if w["haengt"] else "käme durch"), flush=True)
                    try: print(hoertest_fenster_zeile(hoertest_fenster(hoer.ein_kanal(ton, hoer.MIKRO["kanal"]))), flush=True)
                    except Exception as e: print("  Hörtest Whisper-Fenster:", repr(e)[:100], flush=True)
                finally:
                    hoer.LETZTE.clear(); hoer.LETZTE.update(alt_l)
            jetzt = hoer.MIKRO["kanal"]; neu = hoertest_wahl(werte, jetzt)
            gilt = next(w for w in werte if w["kanal"] == neu)
            satz = f"{'Leiser ' if leise else ''}Hörtest fertig. Verstanden habe ich {gilt['woerter']} von {gilt['von']} Wörtern."
            if neu != jetzt:
                try:
                    import einstellungen
                    einstellungen.setzen({"mikro_kanal": neu})       # bleibt über den Neustart
                except Exception: pass
                hoer.MIKRO["kanal"] = neu
                print(f"  Hörtest: Kanal {neu} versteht klar besser als {'die Mischung' if jetzt == 'mittel' else 'Kanal ' + jetzt}: eingestellt", flush=True)
                E("info", f"Hörtest: Mikrofon-Kanal {neu} eingestellt")
                satz += f" Über Kanal {'null' if neu == '0' else 'eins'} höre ich dich besser, das habe ich eingestellt."
            else:
                print(f"  Hörtest: kein Kanal klar besser, es bleibt bei {'der Mischung' if jetzt == 'mittel' else 'Kanal ' + jetzt}", flush=True)
            if gilt["abstand_db"] < 10: satz += " Deine Stimme war am Mikrofon kaum lauter als das Rauschen."
            elif gilt["vad_03_s"] < 1.0: satz += " Ich habe kaum Sprache erkannt."
            if leise and gilt.get("haengt"):
                satz += {"die": " Ohne meinen Namen hätte ich gar nicht gemerkt, dass du sprichst.", "Whis": " Ohne meinen Namen hätte ich den Satz als zu unsicher verworfen.",
                         "zu l": " Ohne meinen Namen hätte ich das für ein Gespräch weiter weg gehalten."}.get(gilt["haengt"][:4].rstrip(), "")
            elif leise: satz += " Auch ohne meinen Namen wäre der Satz bei mir angekommen."
            E("info", f"Hörtest{' leise' if leise else ''}: {gilt['woerter']} von {gilt['von']} Wörtern, Abstand {gilt['abstand_db']:.0f} dB, Gleichlauf {gleich:.2f}"
                      + (f", hängt: {gilt['haengt']}" if gilt.get("haengt") else ""))
            self.sprechen(zahlen_ausschreiben(satz), auftakt="stolz" if gilt["woerter"] >= gilt["von"] - 1 else "nachdenklich", merken=False, woertlich=True)
        except Exception as e:
            print("  Hörtest:", repr(e)[:160], flush=True)
        finally:
            self.hoertest_bis = 0.0

    def satz_davor(self):
        """Der letzte Satz eines Menschen im Verlauf, auf den sich „Merk dir das“ bezieht: sicher verstanden, ein richtiger Satz
        (mindestens 3 Wörter), selbst keine Merk-Bitte, höchstens zwei Wortwechsel zurück. → Satz mit Punkt oder None."""
        for m in reversed(self.verlauf[-4:]):
            c = m.get("content")
            if m.get("role") != "user" or not isinstance(c, str) or c.startswith("(") or id(m) in self.unsicher: continue
            c = re.sub(r"^\W*(hey\s+|hallo\s+)?momo\W+", "", c, flags=re.I).strip()
            if MERK_BITTE.search(c) or MERK_DAS.search(c) or "?" in c or len(re.findall(r"\w+", c)) < 3: continue
            return c.rstrip(".!") + "."
        return None

    def merk_ablegen(self, wer, satz, wie=""):
        """Einen Satz auf Bitte ins Gedächtnis legen, dem Menschen zugeordnet. wie: Zusatz fürs Protokoll (z. B. „Name genannt“)."""
        import wiki
        eid = self.mem.wiki.lernen(" ".join(wiki._woerter(satz)[:3]) or "Notiz", f"{wer} hat gesagt: {satz}", art="wissen", ueber=[wer], von=wer, sicher=1.0)
        if eid: self.zuletzt_gelernt = [eid]; self.tat = (f"Du hast dir auf Bitte von {wer} gemerkt: {satz}", time.time())
        print(f"  Gemerkt auf Bitte ({wer}{', ' + wie if wie else ''}): {satz}"); E("merken", f"Auf Bitte{' (' + wie + ')' if wie else ''}: {satz}")
        return eid

    def dialog_offen(self):
        L_ = getattr(self, "lektion", None)
        if L_ and time.monotonic() - L_["t"] < UNTERRICHT_OFFEN_S: return True       # Antwort in der Unterrichts-Stunde
        return bool(self.dialog and time.monotonic() - self.dialog["t"] < DIALOG_S)

    def dialog_antwort(self, text, t_ende=None):
        """Momo hat etwas gefragt (Musikrichtung, welche Playlist, wann erinnern): Ist dieser Satz die Antwort darauf?
        → True, wenn ja (dann ist er verarbeitet). Etwas ganz anderes läuft normal weiter; die Frage bleibt DIALOG_S offen."""
        d = self.dialog
        if not d: return False
        if time.monotonic() - d["t"] > DIALOG_S:
            self.dialog = None; return False
        k = re.sub(r"^\W*(hey\s+|hallo\s+)?momo\W+", "", text, flags=re.I).strip().lower().strip(" .!?")
        if d["art"] == "profil":                         # Antwort auf „Wie alt bist du?“ / „er oder sie?“ (profil.py)
            v_ = profil.antwort(d["feld"], k) if profil else None
            if v_ is None or self.gast or not getattr(self, "letzter_sicher", True): return False    # etwas anderes: läuft normal weiter
            self.dialog = None
            if PROFIL: PROFIL.setzen(d["name"], d["feld"], v_, art=d.get("tierart", "mensch"))
            print(f"  Profil: {d['name']}: {d['feld']} gemerkt (Antwort auf Momos Frage)", flush=True); E("merken", f"Profil: {d['name']}: {d['feld']}")
            self.sprechen(wahl(S_PROFIL_DANKE), auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True); return True
        if d["art"] in ("vergessen_sicher", "vergiss_eintrag"):
            if NEIN.search(k) or DIALOG_NEIN.search(k):
                self.dialog = None; print("  Löschen: Nein auf die Rückfrage, nichts gelöscht")
                self.sprechen(wahl(S_VERGISS_BLEIBT), mensch=text, t_ende=t_ende, woertlich=True); return True
            if JA.search(k) and len(k.split()) <= 6:
                self.dialog = None
                if d["art"] == "vergessen_sicher":
                    _r, gab = self.person_vergessen(d["name"])
                    self.sprechen((S_VERGESSEN if gab else S_VERGESSEN_NIX)[0].format(n=d["name"]), auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True)
                else:
                    for i in d["ids"]: self.mem.wiki.zuruecknehmen(i)
                    if hasattr(self.mem.wiki, "gespraech_verwerfen"): self.mem.wiki.gespraech_verwerfen(d["ids"])      # an dieses Gespräch nicht mehr anknüpfen
                    self.zuletzt_gelernt = []
                    print("  Vergessen auf Bitte (nach Rückfrage): " + d["text"]); E("merken", "Vergessen: " + d["text"])
                    self.sprechen("Okay, vergessen: " + d["text"], auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True)
                return True
            return False                                    # etwas anderes: die Rückfrage bleibt DIALOG_S offen
        if d["art"] == "tv_vergessen":
            if NEIN.search(k) or DIALOG_NEIN.search(k):
                self.dialog = None; print("  Fernsehen vergessen: Nein auf die Rückfrage, nichts zurückgenommen")
                self.sprechen(wahl(S_VERGISS_BLEIBT), mensch=text, t_ende=t_ende, woertlich=True); return True
            if JA.search(k) and len(k.split()) <= 5 and getattr(self, "letzter_sicher", True):
                self.dialog = None; n_ = self.mem.wiki.quelle_zuruecknehmen("Fernsehen")
                print(f"  Fernsehen vergessen (nach Rückfrage): {n_} Einträge zurückgenommen"); E("merken", f"Fernsehen vergessen: {n_} Einträge")
                self.sprechen("Okay, alles aus dem Fernsehen ist vergessen.", auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True); return True
            return False
        if d["art"] == "aus_sicher":
            if time.monotonic() - d["t"] > AUS_FRAGE_S:
                self.dialog = None; print("  Ausschalten: keine Bestätigung in der Zeit, Momo bleibt an"); return False
            if NEIN.search(k) or DIALOG_NEIN.search(k) or (JA.search(k) and AUS_VORBEHALT.search(k)):
                self.dialog = None; print("  Ausschalten: Nein oder Ja mit Vorbehalt auf die Rückfrage, Momo bleibt an")
                self.sprechen(wahl(S_AUS_BLEIBT), mensch=text, t_ende=t_ende, woertlich=True); return True
            if JA.search(k) and len(k.split()) <= 5 and getattr(self, "letzter_sicher", True):
                self.dialog = None; print("  Ausschalten: Ja auf die Rückfrage")
                self.hoere("Momo, schalt dich aus.", t_ende=t_ende, bestaetigt=True); return True
            # Den Befehl auf die Rückfrage hin wiederholt („Schalt dich aus!“, ohne „Momo“): auch das ist die Bestätigung. Am Gerät
            # Rückfrage, dann dreimal „Befehl ohne Momo – sag: Momo, schalt dich aus“, Momo blieb an.
            if AUS.search(k) and not AUS_VORBEHALT.search(k) and len(k.split()) <= 8:
                self.dialog = None; print("  Ausschalten: Befehl auf die Rückfrage wiederholt – gilt als Ja")
                self.hoere("Momo, schalt dich aus.", t_ende=t_ende, bestaetigt=True); return True
            if JA.search(k) and len(k.split()) <= 3:
                if d.get("nachgefragt"):
                    self.dialog = None; print("  Ausschalten: nach der Nachfrage wieder Ja (undeutlich) – gilt")
                    self.hoere("Momo, schalt dich aus.", t_ende=t_ende, bestaetigt=True); return True
                d["nachgefragt"], d["t"] = True, time.monotonic()
                print("  Ausschalten: Ja nur undeutlich gehört – Momo fragt noch einmal deutlich nach")
                self.sprechen(S_AUS_NOCHMAL[0], mensch=text, t_ende=t_ende, woertlich=True); return True
            return False                                    # etwas anderes: er bleibt an, die Rückfrage läuft nach AUS_FRAGE_S ab
        if d["art"] == "person_umbenennen":
            if NEIN.search(k) or DIALOG_NEIN.search(k):
                self.dialog = None; print("  Mensch umbenennen: Nein auf die Rückfrage, nichts geändert", flush=True)
                self.sprechen("Okay, dann bleibt es so.", mensch=text, t_ende=t_ende, woertlich=True); return True
            if JA.search(k) and len(k.split()) <= 5 and getattr(self, "letzter_sicher", True):
                self.dialog = None
                r_ = self.person_umbenennen(d["alt"], d["name"])
                self.sprechen(f"Gemerkt. Ab jetzt heißt es {d['name']}." if r_ else f"Unter {d['alt']} habe ich nichts mehr gefunden.", mensch=text, t_ende=t_ende, woertlich=True); return True
            return False                                    # etwas anderes: die Rückfrage läuft nach DIALOG_S ab, nichts geändert
        if d["art"] in ("geraeusch_umlernen", "geraeusch_vergessen", "geraeusch_umbenennen"):
            if NEIN.search(k) or DIALOG_NEIN.search(k):
                self.dialog = None; print(f"  Geräusch: Nein auf die Rückfrage ({d['art']}), nichts geändert", flush=True)
                self.sprechen(S_GERAEUSCH_LASSEN[0], mensch=text, t_ende=t_ende, woertlich=True); return True
            if JA.search(k) and len(k.split()) <= 5 and getattr(self, "letzter_sicher", True):
                self.dialog = None
                if d["art"] == "geraeusch_umbenennen":
                    import geraeusche
                    ok_ = geraeusche.umbenennen(d["alt"], d["name"])
                    print(f"  Geräusch umbenannt: „{d['alt']}“ → „{d['name']}“" + ("" if ok_ else " (alter Name war nicht mehr da)"), flush=True)
                    E("merken", f"Geräusch umbenannt: {d['alt']} → {d['name']}")
                    if self.geraeusch.get("name") == d["alt"]: self.geraeusch["name"] = d["name"]
                    if (self.geraeusch.get("zuletzt") or {}).get("name") == d["alt"]: self.geraeusch["zuletzt"]["name"] = d["name"]
                    self.sprechen(S_GERAEUSCH_UMBENANNT[0].format(n=d["name"]), mensch=text, t_ende=t_ende, woertlich=True); return True
                if d["art"] == "geraeusch_umlernen":
                    print(f"  Geräusch richtiggestellt: „{d['alt']}“ war {d['name']}", flush=True)
                    self.geraeusch_lernen(d["name"], d["bild"], text, t_ende); return True
                import geraeusche
                ok_ = geraeusche.vergessen(d["name"])
                print(f"  Geräusch vergessen: {d['name']}" + ("" if ok_ else " (war nicht mehr da)"), flush=True); E("merken", f"Geräusch vergessen: {d['name']}")
                if self.geraeusch.get("name") == d["name"]: self.geraeusch["name"] = None
                self.sprechen(S_GERAEUSCH_VERGESSEN[0].format(n=d["name"]), mensch=text, t_ende=t_ende, woertlich=True); return True
            return False                                    # etwas anderes: die Rückfrage läuft nach DIALOG_S ab, nichts geändert
        if d["art"] == "geraeusch_name":
            if GERAEUSCH_WEISS_NICHT.search(k) and len(k.split()) <= 5:
                self.dialog = None; self.sprechen("Okay, dann lasse ich es.", mensch=text, t_ende=t_ende, woertlich=True); return True
            na_ = geraeusch_antwort(text)
            if not na_:
                # spricht vom Gerät oder nennt einen Namen, den er nicht greifen kann: einmal nachfragen statt ins Gespräch abzubiegen
                if not d.get("nachgefragt") and "?" not in text and (GERAEUSCH_GERAET.search(text) or re.search(r"\b(heißt|namen?|roboter)\b", text, re.I)):
                    d["nachgefragt"], d["t"] = True, time.monotonic()
                    print("  Geräusch: Antwort ohne greifbaren Namen, Momo fragt nach", flush=True)
                    self.sprechen(S_GERAEUSCH_NOCHMAL[0], auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
                return False                                 # etwas anderes: die Frage bleibt DIALOG_S offen
            self.dialog = None; self.geraeusch_lernen(na_[0], d["bild"], text, t_ende, art=na_[1]); return True
        if d["art"] == "stimme_lernen":
            if DIALOG_NEIN.search(k) and len(k.split()) <= 4:
                self.dialog = None; self.sprechen(S_STIMME_AUS[0], mensch=text, t_ende=t_ende, woertlich=True); return True
            v = STIMMEN.LETZTER.get("v") if STIMMEN is not None and time.time() - STIMMEN.LETZTER.get("t", 0) < 15 else None
            if STIMMEN is not None: STIMMEN.LETZTER["v"] = None
            d["t"] = time.monotonic()
            if v is None:                                   # zu kurz oder keine Sprache darin
                self.sprechen(S_STIMME_KURZ[0], mensch=text, t_ende=t_ende, woertlich=True); return True
            d["v"].append(v); d.setdefault("f0", []).append(STIMMEN.LETZTER.get("f0"))
            if len(d["v"]) < STIMMEN.EINLERN_SAETZE:
                self.sprechen(S_STIMME_WEITER[min(len(d["v"]) - 1, len(S_STIMME_WEITER) - 1)], mensch=text, t_ende=t_ende, woertlich=True); return True
            self.dialog = None
            ok, r = STIMMEN.einlernen(d["name"], d["v"], d.get("f0")) if hasattr(STIMMEN, "tonhoehe") else STIMMEN.einlernen(d["name"], d["v"])
            print("  " + r); E("merken", r)
            self.sprechen((S_STIMME_FERTIG[0] if ok else S_STIMME_PASST_NICHT[0]).format(n=d["name"]), auftakt="stolz" if ok else "verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        if d["art"] == "merk_wer":
            if DIALOG_NEIN.search(k):
                self.dialog = None; self.sprechen(S_MERK_LASSEN[0], mensch=text, t_ende=t_ende, woertlich=True); return True
            roh = re.sub(r"^\W*(hey\s+|hallo\s+)?momo\W+", "", text, flags=re.I).strip()
            name = vorstellung(roh) or (NAME_ICHBIN.search(roh).group(1) if NAME_ICHBIN.search(roh) else None)
            if not name:                                    # nur der Name: „Tom.“ / „Von Tom.“ / „Das ist von mir, Tom.“
                w_ = [x for x in re.findall(r"[A-Za-zÄÖÜäöüß-]+", roh) if x.lower() not in ("von", "vom", "das", "ist", "mir", "ich", "bin", "es", "der", "die", "hier")]
                if 1 <= len(w_) <= 2 and len(roh.split()) <= 6: name = w_[0]
            if not name or name.lower() in KEIN_NAME: return False
            wer = self.bekannter(name)
            if wer:                                         # der Name gehört zu jemandem, den Momo kennt: ablegen
                self.dialog = None
                self.merk_ablegen(wer, d["satz"], "Name genannt, nicht erkannt")
                self.sprechen(f"Gemerkt, {wer}.", auftakt="stolz", mensch=text, t_ende=t_ende, woertlich=True); return True
            # Unbekannter Name: Der Satz wartet 3 Minuten. Stimmt der Mensch dem Kennenlernen zu, wird er danach abgelegt (namen_fluss).
            self.dialog = None
            self.merk_offen = (d["satz"], name[:1].upper() + name[1:], time.time())
            self.name_gefragt_t = time.time()
            print(f"  Merken auf Bitte: {name} kennt Momo noch nicht, der Satz wartet auf das Kennenlernen")
            return False
        if d["art"].startswith("musik") and DIALOG_NEIN.search(k):
            self.dialog = None; E("musik", "abgebrochen")
            self.sprechen("Okay, dann keine Musik.", mensch=text, t_ende=t_ende, woertlich=True); return True
        if d["art"] == "musik_richtung":
            if len(k.split()) > 8 or "?" in text: return False
            q = " ".join(re.sub(r"\b(ich|möchte|will|hätte|gern|gerne|bitte|mal|am liebsten|lieber|was|etwas|irgendwas|irgendetwas|mit|so|eher|vielleicht|musik|music|hören|spiel\w*|"
                                r"mach\w*|eine?[nrms]?|die|der|das|richtung|playlist\w*|auf|und|oder|egal|mir|ist|such\w*|dir|du|aus|ja|okay|ok|hm+|äh+|nimm|wäre|schön|gut|"
                                r"soundcloud|sound cloud|youtube|you tube|an|anmachen|los|starte\w*|von|bei|musiker)\b", " ", k).split())
            self.dialog = None
            print(f"  Musik: Richtung {q or '(egal)'!r}"); E("musik", f"Richtung: {q or 'egal'}")
            self.musik_vorschlagen(q or musik.STANDARD, d["dienst"], text, t_ende); return True
        if d["art"] == "musik_wahl":
            zeigen = d["funde"][d["ab"]:d["ab"] + 3]
            if re.search(r"\b(andere[ns]?|weitere[ns]?|mehr|noch welche|was anderes|die nächsten)\b", k):
                if d["ab"] + 3 >= len(d["funde"]):
                    self.sprechen("Mehr habe ich nicht gefunden. Soll ich eine von diesen spielen?", mensch=text, t_ende=t_ende, woertlich=True)
                    d["t"] = time.monotonic(); return True
                self.musik_vorschlagen(d["q"], d["dienst"], text, t_ende, funde=d["funde"], ab=d["ab"] + 3); return True
            i = wahl_index(k, [f[0] for f in zeigen])
            if i is None: return False
            self.musik_waehlen(zeigen[i], text, t_ende, weitere=d["funde"]); return True
        if d["art"] == "termin_zeit" and alltag:
            if DIALOG_NEIN.search(k):
                self.dialog = None; self.sprechen("Okay, dann nicht.", mensch=text, t_ende=t_ende, woertlich=True); return True
            b = dict(d["b"]); b.pop("fehlt", None)
            da_, u = alltag.dauer(k), alltag.uhrzeit(k if re.search(r"\b(um|gegen|auf)\b", k) else "um " + k, frueh=b["was"] == "wecker")
            if da_ and (b["was"] == "timer" or not u): b["s"], b["t"] = da_[0], time.time() + da_[0]
            elif u and b["was"] != "timer": b["t"] = u[0]
            else: return False
            self.dialog = None
            satz, auftakt = self.alltag_tun(b)
            self.sprechen(zahlen_ausschreiben(satz), auftakt=auftakt, mensch=text, t_ende=t_ende, woertlich=True); return True
        return False

    # ------------------------------------------------------------------ Alltag: Timer, Wecker, Erinnerungen, Nachrichten, Listen
    def anwesend(self):
        """Wen Momo gerade belegt vor sich hat: bekanntes Gesicht im Bild oder eben erkannte Stimme."""
        da = set()
        p = SEHEN.SICHT.get("person") if SEHEN else None
        if p and p != "?": da.add(p)
        if self.stimme_person[0] and time.time() - self.stimme_person[2] < 60: da.add(self.stimme_person[0])
        return da

    def bekannter(self, name):
        """Der gespeicherte Name eines Menschen, den Momo kennt (Schreibweise egal, Whisper schreibt Namen oft anders)."""
        alle = set((SEHEN.namen() if SEHEN else []) + self.mem.personen() + [n for n, _ in (STIMMEN._BEKANNT if STIMMEN else [])]) - {"?", "", None}
        k = (name or "").strip().lower()
        for n in alle:
            if n.lower() == k: return n
        gut = [(difflib.SequenceMatcher(None, n.lower(), k).ratio(), n) for n in alle]
        return max(gut)[1] if gut and max(gut)[0] >= 0.8 else None

    def alltag_befehl(self, text, t_ende=None, sicher=True):
        """Timer, Wecker, Erinnerung, Nachricht, Liste, Tagesüberblick als fester Satz (alltag.befehl). → True, wenn es einer war."""
        if alltag is None or self.alltag is None: return False
        b = alltag.befehl(text)
        if not b or (not sicher and b["was"] in ("nachricht", "liste_leeren", "termin_weg")): return False
        if b["was"] == "ueberblick":
            wer = next(iter(self.anwesend()), None) or self.kennt_wohl()
            self.ueberblick_ergebnis = zahlen_ausschreiben(self.ueberblick_text(wer))
            print("  Alltag: Tagesüberblick"); E("alltag", "Tagesüberblick")
            self.antworten(text, t_ende=t_ende)
            if wer and wer != "?": self.ausrichten(wer)
            return True
        r = self.alltag_tun(b)
        if r is None: return False
        self.sprechen(zahlen_ausschreiben(r[0]), auftakt=r[1], mensch=text, t_ende=t_ende, woertlich=True)
        if self.dialog and self.dialog["art"] == "termin_zeit": self.dialog["t"] = time.monotonic()
        return True

    def alltag_tun(self, b, streng=False):
        """Führt aus, was alltag.befehl erkannt hat oder das große Gehirn per Werkzeug will. → (Satz, Ausdruck) oder None
        (None nur ohne streng: der Satz war wohl doch kein Auftrag, dann antwortet das Sprachmodell)."""
        a, was, jetzt = self.alltag, b["was"], time.time()
        wer = next(iter(self.anwesend()), None) or self.kennt_wohl()
        if wer == "?": wer = None
        if b.get("fehlt") == "zeit":
            self.dialog = {"art": "termin_zeit", "b": b, "t": time.monotonic()}
            return {"timer": "Wie lange soll der Timer laufen?", "wecker": "Um wie viel Uhr soll ich dich wecken?"}.get(was, "Wann soll ich dich erinnern?"), "neugierig"
        if was == "timer":
            a.termin("timer", jetzt + b["s"], b.get("text", ""), von=wer, dauer_s=b["s"])
            print(f"  Alltag: Timer {b['s']} s" + (f" ({b.get('text')})" if b.get("text") else "")); E("alltag", f"Timer gestellt: {alltag.dauer_wort(b['s'])}" + (f" für {b['text']}" if b.get("text") else ""))
            return f"Okay, Timer auf {alltag.dauer_wort(b['s'])}" + (f" für {b['text']}" if b.get("text") else "") + ". Ich sag Bescheid.", "freude"
        if was == "wecker":
            a.termin("wecker", b["t"], von=wer)
            print(f"  Alltag: Wecker {time.strftime('%d.%m. %H:%M', time.localtime(b['t']))}"); E("alltag", f"Wecker gestellt: {alltag.zeit_wort(b['t'])}")
            return f"Okay, ich wecke dich {alltag.zeit_wort(b['t'])}.", "freude"
        if was == "erinnerung":
            fuer = b.get("fuer")
            if fuer and (fuer.lower() in ("mich", "ich", "mir", "uns", "dich") or (wer and fuer.lower() == wer.lower())): fuer = None
            if fuer:
                kennt = self.bekannter(fuer)
                if not kennt: return f"Ich kenne niemanden, der {fuer} heißt. Erinnern kann ich nur Menschen, die ich kenne.", "verlegen"
                fuer = kennt
            t = (b.get("text") or "").strip()
            a.termin("erinnerung", b["t"], t, fuer=fuer, von=wer)
            print(f"  Alltag: Erinnerung {time.strftime('%d.%m. %H:%M', time.localtime(b['t']))}" + (f" für {fuer}" if fuer else "") + f": {t or '–'}")
            E("alltag", f"Erinnerung gemerkt: {alltag.zeit_wort(b['t'])}" + (f" für {fuer}" if fuer else "") + (f": {t}" if t else ""))
            return f"Okay, ich erinnere {fuer or 'dich'} {alltag.zeit_wort(b['t'])}" + (f" {t}" if re.match(r"(an|ans)\b", t) else "") + ".", "freude"
        if was == "termine_lesen":
            off = a.offene(b.get("art"))
            if not off: return {"timer": "Es läuft kein Timer.", "wecker": "Es ist kein Wecker gestellt."}.get(b.get("art"), "Du hast gerade keine Erinnerungen, Wecker oder Timer."), None
            teile = []
            for e in off[:5]:
                if e["art"] == "timer": teile.append(f"ein Timer{' für ' + e['text'] if e['text'] else ''}, noch {alltag.dauer_wort(max(0, e['t'] - jetzt))}")
                elif e["art"] == "wecker": teile.append(f"ein Wecker {alltag.zeit_wort(e['t'])}")
                else: teile.append(f"eine Erinnerung {alltag.zeit_wort(e['t'])}" + (f" für {e['fuer']}" if e.get("fuer") else "") + (f": {e['text']}" if e["text"] else ""))
            return "Es gibt " + "; ".join(teile) + ".", None
        if was == "termin_weg":
            weg = a.termin_weg(b.get("art"), b.get("alle", False))
            if not weg: return {"timer": "Es läuft kein Timer.", "wecker": "Es ist kein Wecker gestellt."}.get(b.get("art"), "Da gibt es nichts zu löschen."), None
            E("alltag", f"gelöscht: {len(weg)} × {weg[0]['art']}")
            wort = {"timer": "Der Timer", "wecker": "Der Wecker"}.get(weg[0]["art"], "Die Erinnerung")
            return (f"{wort} ist gelöscht." if len(weg) == 1 else f"{len(weg)} Einträge sind gelöscht."), None
        if self.gast: return "Im Gäste-Modus merke ich mir nichts, auch keine Listen und Nachrichten.", "verlegen"
        if was == "nachricht":
            an = self.bekannter(b["an"])
            if not an: return (f"Ich kenne niemanden, der {b['an']} heißt. Nachrichten richte ich nur Menschen aus, die ich kenne.", "verlegen") if streng else None
            if an in self.anwesend(): return (f"{an} ist gerade hier. Sag es direkt.", "frech") if streng else None
            if not wer: return "Nachrichten nehme ich nur von Menschen an, die ich kenne.", "skeptisch"
            a.nachricht(an, wer, b["text"], b.get("satz", ""))
            print(f"  Alltag: Nachricht von {wer} für {an} gemerkt"); E("alltag", f"Nachricht von {wer} für {an} gemerkt")
            return f"Okay, ich richte es {an} aus, sobald ich {an} sehe oder höre.", "freude"
        name = alltag.LISTEN.get(b.get("liste"), "Liste")
        if was == "liste_dazu":
            neu = a.liste_dazu(b["liste"], b.get("eintraege") or [], von=wer)
            if not neu: return ("Das steht schon drauf." if b.get("eintraege") else "Was soll ich aufschreiben?"), None
            E("alltag", f"{name}: dazu {', '.join(neu)}")
            return f"Okay, auf der {name}: {_aufzaehlen(neu)}.", "freude"
        if was == "liste_weg":
            weg = a.liste_weg(b["liste"], b.get("eintraege") or [])
            if not weg: return f"Das steht nicht auf der {name}.", None
            E("alltag", f"{name}: gestrichen {', '.join(weg)}")
            return f"Gestrichen: {_aufzaehlen(weg)}.", None
        if was == "liste_leeren":
            n = a.liste_leeren(b["liste"]); E("alltag", f"{name} geleert ({n} Einträge)")
            return (f"Die {name} ist jetzt leer." if n else f"Die {name} war schon leer."), None
        if was == "liste_lesen":
            l = a.liste(b["liste"])
            return (f"Auf der {name} " + ("steht" if len(l) == 1 else "stehen") + f": {_aufzaehlen(l)}." if l else f"Die {name} ist leer."), None
        return None

    def alltag_takt(self):
        """Aus leben(), jede halbe Sekunde: fällige Timer, Wecker, Erinnerungen melden."""
        if not self.alltag: return
        for e in self.alltag.faellig():
            threading.Thread(target=self.termin_melden, args=(e,), daemon=True).start()

    def termin_melden(self, e):
        """Ein Timer, Wecker oder eine Erinnerung ist fällig: aufwachen, ausreden lassen, sagen. Ist die Erinnerung für jemanden,
        der gerade nicht da ist, sagt Momo sie trotzdem einmal in den Raum und noch einmal, sobald er den Menschen erkennt."""
        try:
            print(f"  Alltag: {e['art']} fällig" + (f" für {e['fuer']}" if e.get("fuer") else "") + (f": {e['text']}" if e.get("text") else ""))
            E("alltag", f"{e['art'].capitalize()} fällig" + (f" für {e['fuer']}" if e.get("fuer") else "") + (f": {e['text']}" if e.get("text") else ""))
            self.tiefschlaf = False; self.regt("ansprache")
            for _ in range(120):                              # nicht mitten in einen Satz platzen
                if not (self.spricht.is_set() or self.denkt.locked()): break
                time.sleep(0.25)
            da = self.anwesend()
            self.sprechen(zahlen_ausschreiben(termin_satz(e)), auftakt="ueberrascht" if "ueberrascht" in AUSDRUECKE else None, merken=False, woertlich=True)
            if e.get("fuer") and e["fuer"] not in da:
                print(f"  Alltag: {e['fuer']} ist nicht zu sehen oder zu hören, die Erinnerung bleibt offen, bis Momo {e['fuer']} erkennt"); return
            self.alltag.erledigt(e["id"])
            if e["art"] == "wecker":                          # keiner hat reagiert: nach 30 s noch einmal
                vorher = self.letzte_mensch
                time.sleep(30)
                if self.letzte_mensch == vorher and not self.anwesend():
                    self.sprechen(zahlen_ausschreiben(termin_satz(e)), merken=False, woertlich=True)
        except Exception as ex:
            print("  Alltag:", repr(ex)[:160])

    def ausrichten(self, name):
        """Momo erkennt einen Menschen: wartende Erinnerungen und hinterlassene Nachrichten für ihn sagen (einmal)."""
        if not name or name == "?" or self.gast or not self.alltag: return
        try:
            for e in self.alltag.wartet_auf(name):
                print(f"  Alltag: Erinnerung für {name} nachgeholt"); E("alltag", f"Erinnerung für {name} nachgeholt")
                self.sprechen(zahlen_ausschreiben(termin_satz(e, spaeter=True)), merken=False, woertlich=True)
                self.alltag.erledigt(e["id"])
            for n in self.alltag.nachrichten_fuer(name):
                print(f"  Alltag: Nachricht von {n['von']} an {name} ausgerichtet"); E("alltag", f"Nachricht von {n['von']} an {name} ausgerichtet")
                self.sprechen(nachricht_satz(n), auftakt="neugierig", woertlich=True)
        except Exception as ex:
            print("  Alltag:", repr(ex)[:160])

    def ueberblick_text(self, wer=None):
        """Was heute ansteht, als Angaben für das Sprachmodell: Datum, Wetter, Termine von heute, wartende Nachrichten, Listen."""
        lt = time.localtime()
        teile = [f"Heute ist {time.strftime('%A')}, der {lt.tm_mday}.{lt.tm_mon}., es ist {lt.tm_hour} Uhr {lt.tm_min}."]
        if wetter and SUCH_ORT:
            try:
                wt = wetter.auskunft(SUCH_ORT)
                if wt: teile.append("Wetter: " + wt[:600])
            except Exception: pass
        if self.alltag:
            heute = self.alltag.heute()
            teile.append("Heute steht an: " + "; ".join(f"{e['art'].capitalize()} {alltag.zeit_wort(e['t'])}" + (f" für {e['fuer']}" if e.get("fuer") else "") + (f" ({e['text']})" if e["text"] else "")
                                                         for e in heute) + "." if heute else "Für heute sind keine Wecker und Erinnerungen gestellt.")
            if wer and wer != "?" and not self.gast:
                n = len(self.alltag.nachrichten_fuer(wer, abholen=False))
                if n: teile.append(f"Für {wer} wartet {'eine Nachricht' if n == 1 else f'{n} Nachrichten'}; du richtest sie gleich im Anschluss aus.")
            for k, name in alltag.LISTEN.items():
                l = self.alltag.liste(k)
                if l: teile.append(f"Auf der {name} stehen {len(l)} Dinge: {_aufzaehlen(l[:8])}.")
        try:
            kal = self.kalender_heute(wer)                    # Termine aus dem hinterlegten Kalender dieses Menschen (post.py)
            if kal: teile.append(kal)
        except Exception as e: print("  Kalender:", repr(e)[:100])
        return " ".join(teile)

    def wo_ist(self, ding):
        """Wo ein Gegenstand zuletzt war: was die Kamera gerade sieht und was im Gedächtnis dazu steht."""
        ding, teile = (ding or "").strip(), []
        kern = re.sub(r"^(mein\w*|dein\w*|der|die|das|den|unser\w*)\s+", "", ding, flags=re.I).lower()
        sieht = [d["name"] for d in (SEHEN.SICHT.get("dinge") or [])] if SEHEN else []
        treffer = [n for n in sieht if kern and (kern in n.lower() or n.split()[-1].lower() in kern)]
        if treffer: teile.append(f"Deine Kamera sieht gerade: {', '.join(treffer)}.")
        else:
            zs = wo_satz(ding, getattr(self, "gesehen_zuletzt", {}))      # wann und wo die Kamera es zuletzt gesehen hat
            if zs: teile.append("Aus der Kamera: " + zs)
        if not self.gast:
            for z in self.mem.wiki.suchen(kern, tuple(self.anwesend()), n=3, nur_treffer=True): teile.append("Aus dem Gedächtnis: " + z["text"])
        return " ".join(teile) or f"Zu „{ding}“ siehst du gerade nichts und hast nichts im Gedächtnis. Sag das ehrlich."

    def telefon_schauen(self, text, t_ende=None):
        """„Momo, hier am Telefon“ / „Schau mal aufs Handy, wer das ist“: genau hinsehen und sagen, wen er erkennt.
        Erkennung läuft auf dem Roboter, gespeichert wird nichts; neue Menschen merkt er sich so nicht (dafür fragt er wie
        immer nach der Einwilligung, wenn der Mensch selbst vor ihm steht). → True, wenn der Satz so ein Zuruf war."""
        if not TELEFON.search(text) or re.search(r"\bwas\b", text, re.I): return False     # „Was ist das auf dem Foto?“ ist eine Frage ans Seh-Modell
        if self.gast:
            self.sprechen("Im Gäste-Modus erkenne ich niemanden wieder.", mensch=text, t_ende=t_ende, woertlich=True); return True
        if not SEHEN:
            self.sprechen("Meine Augen sind gerade aus.", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        self.g.zeige("neugierig", immer=True)
        vorn = SEHEN.SICHT.get("person") if SEHEN.SICHT.get("gesicht") else None
        r = SEHEN.wer_auf_bild()
        gs = r.get("gesichter") or []
        # Wer ist „am Telefon“? Gesichter auf einem erkannten Bildschirm; sonst alle außer dem Menschen, der vor ihm steht
        # (dem größten Gesicht, wenn mehrere da sind). Ist nur ein Gesicht da, ist es das auf dem Telefon vor der Kamera.
        kand = [g_ for g_ in gs if g_["schirm"]] or ([g_ for g_ in gs[1:]] if len(gs) > 1 else gs)
        namen = []
        for g_ in kand:
            if g_["name"] and g_["name"] not in namen and not (g_["name"] == vorn and len(gs) > 1 and not g_["schirm"]): namen.append(g_["name"])
        fremd = sum(1 for g_ in kand if not g_["name"])
        print(f"  Sehen auf Zuruf (Telefon/Bildschirm): {len(gs)} Gesicht(er) in {r.get('bilder', 0)} Bildern, erkannt: {', '.join(namen) or '–'}, unbekannt: {fremd}"
              + (f" – {r['fehler']}" if r.get("fehler") else ""))
        E("sieht", "auf Zuruf aufs Telefon geschaut: " + (", ".join(namen) if namen else "jemand Unbekanntes" if fremd else "kein Gesicht"))
        M("Gesichter erkennen (auf Zuruf)", "YuNet + SFace", "Jetson")
        if r.get("fehler"): satz, aus = "Das kann ich gerade nicht, mir fehlt dafür ein Modell.", "verlegen"
        elif namen: satz, aus = (f"Das ist {namen[0]}. Hallo {namen[0]}!" if len(namen) == 1 else f"Ich erkenne {_aufzaehlen(namen)}. Hallo!"), "freude"
        elif fremd: satz, aus = "Da ist jemand, den ich nicht kenne.", "neugierig"
        else: satz, aus = "Ich sehe da kein Gesicht. Halt das Telefon bitte näher und ruhig vor meine Kamera.", "suchend" if "suchend" in AUSDRUECKE else "verwirrt"
        if not namen and not r.get("fehler") and STIMMEN and not self.gast:      # kein Gesicht erkannt: vielleicht verrät ihn die Stimme (P-2)
            art_, nm_ = stimme_gehoert(getattr(self, "stimmen_verlauf", [])[:-1], time.time(), Momo.stimme_jetzt(self), STIMMEN.GLEICH)
            if art_ == "sicher": satz, aus = f"Ein Gesicht erkenne ich nicht, aber das ist die Stimme von {nm_}.", "freude"
            elif art_ == "vielleicht": satz, aus = f"Ein Gesicht erkenne ich nicht. Die Stimme klingt ein bisschen nach {nm_}, sicher bin ich nicht.", "nachdenklich"
        self.sprechen(satz, auftakt=aus, mensch=text, t_ende=t_ende, woertlich=True)
        if namen: self.tat = (f"Du hast auf einem Bildschirm {_aufzaehlen(namen)} erkannt", time.time())
        return True

    def bild_nachfragen(self, text, url, lokal):
        """Das lokale Seh-Modell war sich nicht sicher: dasselbe Bild an das große Gehirn auf dem EIGENEN Server (Tom
        ai.example.com, nie ein fremder Dienst). Nicht im Gäste-Modus. MOMO_BILD_FERN=0 schaltet es ab. Nimmt der Server keine
        Bilder (HTTP 400), bleibt es bei der lokalen Antwort, und Momo versucht es eine Stunde nicht wieder."""
        q = None if self.gast else fern_gehirn()
        if not (BILD_FERN and q and url) or time.monotonic() < FERN.get("ohne_bild", 0.0): return None
        self.sprechen("Moment, ich schau nochmal genauer hin.", auftakt="nachdenklich", woertlich=True)
        n = [{"role": "system", "content": "Du bist Momo, ein kleiner Roboter. Alles, was du schreibst, wird laut gesprochen. Das Bild zeigt, was deine Kamera gerade sieht. "
              "Beantworte die Frage aus dem Bild: kurz und konkret, höchstens zwei Sätze, auf Deutsch. Nenne nur, was eindeutig zu sehen ist. Erkennst du es auch nicht, sag das ehrlich."},
             {"role": "user", "content": mit_bild(text, url)}]
        t0 = time.monotonic()
        try:
            with _fern_anfrage(q, {"messages": n, "temperature": 0.3, "max_tokens": 300, "stream": False, "chat_template_kwargs": {"enable_thinking": False}}, 25) as r:
                je = json.loads(r.read().decode())
            roh = je["choices"][0]["message"].get("content") or ""
            if isinstance(roh, list): roh = " ".join(x.get("text", "") for x in roh if isinstance(x, dict))
            ue = je.get("usage") or {}
            ST(q.get("MODELL"), f"Server {q.get('NAME')}", ue.get("prompt_tokens"), ue.get("completion_tokens"), [{"role": "user", "content": text + " [Bild]"}], roh)
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 404, 415, 422): FERN["ohne_bild"] = time.monotonic() + 3600
            print(f"  Bild ans große Gehirn: nicht möglich ({repr(e)[:100]})" + (", nächster Versuch in einer Stunde" if FERN.get("ohne_bild", 0) > time.monotonic() else ""))
            E("info", "Bild ans große Gehirn: nicht möglich, es bleibt bei der eigenen Antwort")
            self.sprechen("Mehr erkenne ich gerade nicht.", auftakt="verlegen", woertlich=True)
            return None
        antwort = zahlen_ausschreiben(sauber(re.sub(r"<think>.*?</think>", "", roh, flags=re.S)))
        antwort = " ".join(in_saetze(antwort)[:3])
        if not antwort: return None
        print(f"  Bild ans große Gehirn {q.get('NAME')} ({time.monotonic() - t0:.1f} s; lokal unsicher: „{lokal[:60]}“): {antwort}")
        E("sieht", f"Bild ans große Gehirn (eigener Server {q.get('NAME')}), weil die eigene Antwort unsicher war"); M("Bild verstehen (zweiter Blick)", str(q.get("MODELL", "?")), f"Server {q.get('NAME')}")
        self.sprechen(antwort, woertlich=True)
        return antwort

    def nachlauf_los(self):
        """Was ein Werkzeug-Aufruf für nach der Antwort vorgemerkt hat (Musik suchen und starten): jetzt, in eigenem Faden."""
        auf, self.nachlauf = getattr(self, "nachlauf", []), []
        def lauf():
            for f in auf:
                try: f()
                except Exception as e: print("  Nachlauf:", repr(e)[:160])
        if auf: threading.Thread(target=lauf, daemon=True).start()

    # ------------------------------------------------------------------ Post, Kalender, Tagesroutinen
    def post_fragen(self, text, t_ende=None):
        """„Hast du Post für mich?“, „Was steht morgen im Kalender?“: nur für den Menschen, dem das Konto gehört (Kurzname beginnt mit seinem Namen).
        Absender, Betreff und Termine sagt Momo mit festen Sätzen; nichts davon geht an ein Sprachmodell oder ins Gedächtnis. → True, wenn erledigt."""
        ist_post, ist_kal = bool(POST_FRAGE.search(text)), bool(KALENDER_FRAGE.search(text))
        if post is None or not (ist_post or ist_kal): return False
        was = "Post" if ist_post else "Termine"
        wer = None if self.gast else Momo.stimme_jetzt(self)      # die Stimme dieses Satzes; sonst das bekannte Gesicht, wenn es allein im Bild ist
        if not wer and not self.gast and SEHEN is not None and SEHEN.SICHT.get("anzahl", 1) <= 1:
            wer = SEHEN.SICHT.get("person") if SEHEN.SICHT.get("person") not in (None, "?") else None
        if not wer:
            self.sprechen(f"{was} sage ich nur Menschen, die ich kenne." if not self.gast else f"Im Gäste-Modus sage ich nichts über {was}.", auftakt="neutral", mensch=text, t_ende=t_ende, woertlich=True); return True
        konten = post.konten_fuer(wer, "mail" if ist_post else "kalender")
        if not konten:
            if ist_kal and not ist_post: return False            # ohne Kalender-Konto beantwortet der Tagesüberblick die Frage wie bisher
            print(f"  Post: kein Konto für {wer} hinterlegt")
            self.sprechen(f"Für dich ist kein Postfach hinterlegt, {wer}. Das geht in den Einstellungen; der Kurzname des Kontos muss mit deinem Namen anfangen.",
                          auftakt="neutral", mensch=text, t_ende=t_ende, woertlich=True); return True
        self.sprechen("Moment, ich schau nach.", auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True)
        saetze = []
        if ist_post:
            for k in konten[:2]:
                erg = post.post_neu(k)
                print(f"  Post ({k['NAME']}): " + (f"nicht erreichbar ({erg['fehler']})" if erg["fehler"] else f"{erg['n']} ungelesen")); E("alltag", f"Post nachgesehen für {wer}")
                saetze.append(post.post_satz(erg))
        else:
            import datetime
            morgen = bool(re.search(r"\bmorgen\b", text, re.I)) and not re.search(r"\bheute morgen\b", text, re.I)
            tag = datetime.date.today() + datetime.timedelta(days=1 if morgen else 0)
            for k in konten[:2]:
                erg = post.termine(k, tag)
                print(f"  Kalender ({k['NAME']}): " + (f"nicht erreichbar ({erg['fehler']})" if erg["fehler"] else f"{len(erg['termine'])} Termin(e) {'morgen' if morgen else 'heute'}")); E("alltag", f"Kalender nachgesehen für {wer}")
                saetze.append("Ich komme gerade nicht an deinen Kalender." if erg["fehler"] else post.termin_satz(erg["termine"], "morgen" if morgen else "heute"))
        self.sprechen(zahlen_ausschreiben(" ".join(saetze)), auftakt="neutral", woertlich=True)
        return True

    def kalender_heute(self, wer, tag=None, tag_wort="heute"):
        """Termine dieses Menschen aus seinen Kalender-Konten als Satz, "" ohne Konto oder bei Fehler."""
        if post is None or not wer or wer == "?" or self.gast: return ""
        raus = []
        for k in post.konten_fuer(wer, "kalender")[:2]:
            erg = post.termine(k, tag)
            if not erg["fehler"]: raus += erg["termine"]
            else: print(f"  Kalender ({k['NAME']}): nicht erreichbar ({erg['fehler']})")
        return post.termin_satz(raus, tag_wort) if raus else ""

    def routine_befehl(self, text, t_ende=None):
        """„Momo, Morgenroutine an“, „Fass mir abends den Tag zusammen“, „Tagesroutine aus“. → True, wenn es so ein Satz war."""
        b = routinen.befehl(text) if (routinen and ROUTINEN) else None
        if not b: return False
        wer = self.lern_person()
        if not wer:
            self.sprechen("Das merke ich mir nur für Menschen, die ich kenne.", auftakt="neutral", mensch=text, t_ende=t_ende, woertlich=True); return True
        stand = ROUTINEN.setzen(wer, b[1], b[0] == "an")
        print(f"  Tagesroutine für {wer}: morgens {'an' if stand['morgen'] else 'aus'}, abends {'an' if stand['abend'] else 'aus'}"); E("alltag", f"Tagesroutine für {wer} geändert")
        teil = {"morgen": "morgens", "abend": "abends", "beide": "morgens und abends"}[b[1]]
        if b[0] == "aus": satz = f"Gut, {wer}: {teil.capitalize()} sage ich von mir aus nichts mehr."
        else: satz = f"Gut, {wer}: " + {"morgen": "Morgens sage ich dir, was ansteht.", "abend": "Abends fasse ich dir den Tag kurz zusammen.",
                                         "beide": "Morgens sage ich dir, was ansteht, und abends fasse ich den Tag kurz zusammen."}[b[1]]
        self.sprechen(satz, auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def abend_text(self, wer):
        """Kurze Zusammenfassung für den Abend: was Momo heute gelernt hat, was heute noch ansteht, was morgen im Kalender steht."""
        import datetime
        teile = []
        try:
            n = self.mem.wiki.heute_gelernt()
            if n: teile.append(f"Heute habe ich mir {'eine neue Sache' if n == 1 else f'{n} neue Dinge'} gemerkt.")
        except Exception: pass
        if self.alltag:
            heute = self.alltag.heute()
            if heute: teile.append("Heute steht noch an: " + "; ".join(f"{e['art'].capitalize()} {alltag.zeit_wort(e['t'])}" + (f" ({e['text']})" if e["text"] else "") for e in heute[:4]) + ".")
        kal = self.kalender_heute(wer, datetime.date.today() + datetime.timedelta(days=1), "morgen")
        if kal: teile.append(kal)
        return f"Kurz zum Tag, {wer}: " + (" ".join(teile) if teile else "Heute war es ruhig, und für morgen ist nichts vorgemerkt.")

    def routine_lauf(self, wer):
        """Nach der Begrüßung: ist für diesen Menschen die Morgen- oder Abendroutine dran, sagt Momo sie einmal. → Teil oder None."""
        if not ROUTINEN or self.gast or not wer or wer == "?": return None
        teil = ROUTINEN.faellig(wer)
        if not teil: return None
        if teil == "morgen":
            t = self.ueberblick_text(wer)
            t = re.sub(r"(Wetter: [^.]*\.(?: [^.]*\.)?).*?(?= Heute steht an| Für heute| Im Kalender| Für |$)", r"\1", t, count=1, flags=re.S)     # vom Wetter die ersten zwei Sätze
        else:
            t = self.abend_text(wer)
        t = re.sub(r"\bder (\d{1,2})\.(\d{1,2})\.", lambda m_: f"der {tag_wort(int(m_.group(1)))} {MONATE[int(m_.group(2)) - 1]}" if 1 <= int(m_.group(2)) <= 12 else m_.group(0), t)
        ROUTINEN.erledigt(wer, teil)
        print(f"  Tagesroutine ({teil}) für {wer}"); E("alltag", f"Tagesroutine ({'Morgen' if teil == 'morgen' else 'Abend'}) für {wer}")
        self.sprechen(zahlen_ausschreiben(t), auftakt="freude" if teil == "morgen" else "neutral", woertlich=True)
        return teil

    # ------------------------------------------------------------------ Gesten als Antwort (O-7)
    def frage_offen(self):
        """Wartet Momo gerade auf ein Ja oder Nein? → (Art, Zeitpunkt der Frage als Uhrzeit) oder None."""
        mf = getattr(self, "merken_frage", None)
        if mf and time.time() - mf[1] < 90: return "kennenlernen", mf[1]
        d = getattr(self, "dialog", None)
        if d and d.get("art") in ("vergessen_sicher", "vergiss_eintrag") and time.monotonic() - d["t"] < DIALOG_S:
            return d["art"], time.time() - (time.monotonic() - d["t"])
        return None

    def daumen_sehen(self):
        """Ein Blick des eigenen Seh-Modells: Daumen hoch oder runter? → "hoch", "runter" oder None. Nur wenn das Seh-Modell geladen ist."""
        if not (SEHEN and BILD["an"]): return None
        url = kamerabild(BILD_FEIN)
        if not url: return None
        try:
            with LOKAL: r = chat_json([{"role": "user", "content": mit_bild(DAUMEN_FRAGE, url)}], DAUMEN_SCHEMA, max_tokens=30)
            M("Bild verstehen (Daumen)", "Qwen3-VL-4B", "Jetson")
        except Exception as e:
            print("  Geste: Blick nicht möglich:", repr(e)[:100]); return None
        d = (r or {}).get("daumen") if isinstance(r, dict) else None
        return d if d in ("hoch", "runter") else None

    def gesten_antwort(self):
        """Offene Ja/Nein-Frage und der Mensch nickt, schüttelt den Kopf oder zeigt den Daumen: als Antwort werten. → "ja", "nein" oder None."""
        if not GESTEN_AN or not SEHEN or self.gast or not hasattr(SEHEN, "kopf_geste"): return None
        fo = self.frage_offen()
        if not fo: self.geste_frage = None; return None
        ab = max(fo[1], time.time() - (time.monotonic() - self.letzte)) + GESTE_AB_S        # erst nachdem Momo ausgesprochen hat
        if time.time() < ab + 0.8: return None
        try: nah = bool(SEHEN.schaut_her(min_groesse=NAH_GENUG))
        except Exception: nah = False
        if not nah: return None
        # dieselbe Frage wie beim letzten Mal? (Der Zeitpunkt einer Rückfrage wird aus zwei Uhren errechnet und schwankt um Bruchteile.)
        if getattr(self, "geste_frage", None) is None or self.geste_frage["art"] != fo[0] or abs(self.geste_frage["t"] - fo[1]) > 1.0:
            self.geste_frage = {"art": fo[0], "t": fo[1], "blicke": 0, "blick_t": 0.0}
        g, werte = SEHEN.kopf_geste(ab)
        wie = {"nicken": "Nicken", "schuetteln": "Kopfschütteln"}.get(g)
        antwort = {"nicken": "ja", "schuetteln": "nein"}.get(g)
        gf = self.geste_frage
        if antwort is None and time.time() - ab > DAUMEN_AB_S and gf["blicke"] < DAUMEN_BLICKE and time.time() - gf["blick_t"] > DAUMEN_PAUSE_S:
            gf["blicke"] += 1; gf["blick_t"] = time.time()
            d = self.daumen_sehen()
            if d: antwort, wie = ("ja" if d == "hoch" else "nein"), ("Daumen hoch" if d == "hoch" else "Daumen runter")
        if antwort is None or self.frage_offen() is None: return None        # inzwischen gesprochen beantwortet
        if antwort == "ja" and fo[0] != "kennenlernen":      # Löschen lässt sich nicht zurücknehmen: dafür zählt nur ein gesprochenes Ja
            if not gf.get("gesagt"):
                gf["gesagt"] = True
                print(f"  Geste: {wie} gesehen, aber zum Löschen zählt nur ein gesprochenes Ja ({fo[0]})", flush=True)
                self.sprechen(S_GESTE_LOESCHEN, merken=False, woertlich=True)
            return None
        print(f"  Geste: {wie} gilt als {'Ja' if antwort == 'ja' else 'Nein'} auf die Frage ({fo[0]}"
              + (f"; Nicken {werte['nick']} Schwünge, Hub {werte['nick_hub']:.2f}; Schütteln {werte['dreh']}, Hub {werte['dreh_hub']:.2f}" if g else "") + ")", flush=True)
        E("sieht", f"{wie}: gilt als {'Ja' if antwort == 'ja' else 'Nein'}")
        self.geste_t = time.monotonic()
        self.hoere("Ja." if antwort == "ja" else "Nein.", sicher=True)
        return antwort

    def geste_werte(self, text):
        """Fürs Einstellen der Schwellen: Bei einem gesprochenen Ja oder Nein auf eine offene Frage die Kopfbewegung dazu ins Protokoll schreiben."""
        if not (GESTEN_AN and SEHEN and hasattr(SEHEN, "kopf_geste")) or len(text.split()) > 4 or not (JA.search(text) or NEIN.search(text)): return
        fo = self.frage_offen()
        if not fo: return
        g, w = SEHEN.kopf_geste(time.time() - 4.0)
        if w["bilder"] >= 6:
            print(f"  Geste (Messung): gesprochen „{'Nein' if NEIN.search(text) else 'Ja'}“; Kopf dabei: Nicken {w['nick']} Schwünge (Hub {w['nick_hub']:.2f}), "
                  f"Schütteln {w['dreh']} (Hub {w['dreh_hub']:.2f}), {w['bilder']} Bilder → als Geste: {g or 'nichts'}", flush=True)

    # ------------------------------------------------------------------ Kleinigkeiten (O-13)
    def wo_frage(self, text, t_ende=None):
        """„Wo ist mein Handy?“ ohne Sprachmodell: aus dem, was die Kamera gerade sieht und zuletzt gesehen hat (S-A5). Mit erreichbarem großem
        Gehirn beantwortet es die Frage über sein Werkzeug (Kamera und Gedächtnis). → True, wenn der Satz damit erledigt ist."""
        m = WO_IST.search(text)
        if not m or WO_KEIN_DING.search(m.group("ding")) or not SEHEN: return False
        bekannte = set(getattr(SEHEN, "namen", list)()) | {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])} | ({BESITZER} if BESITZER else set())
        if any(re.search(r"\b" + re.escape(n) + r"\b", m.group("ding"), re.I) for n in bekannte if n): return False      # „Wo ist Paul?“: ein Mensch, kein Ding
        if not self.gast and fern_gehirn() is not None: return False
        ding = " ".join(m.group("ding").split())
        im_bild = [d["name"].split(" ", 1)[-1] for d in (SEHEN.SICHT.get("dinge") or [])]
        satz = wo_satz(ding, getattr(self, "gesehen_zuletzt", {}), im_bild)
        if not satz: return False                            # nie gesehen: wie bisher das Gedächtnis (lokales Modell)
        print(f"  Wo ist: {ding} → aus der Kamera beantwortet"); E("sieht", f"gefragt, wo {ding} ist")
        self.sprechen(zahlen_ausschreiben(satz[0].upper() + satz[1:]), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def stoerungen(self):
        """Was außer der Verbindung gerade fehlt, für die Zeile oben auf jeder Seite (S-N3): Ton-Ausgabe, Programm für die Musik. → [{"was", "seit", "s"}]"""
        raus, jetzt = [], time.time()
        tf = getattr(self.stimme, "ton_fehler", None) if getattr(self, "stimme", None) is not None else None
        if tf: raus.append({"was": "Ton (Lautsprecher)", "seit": time.strftime("%H:%M", time.localtime(tf[1])), "s": int(jetzt - tf[1])})
        ff = getattr(musik, "_FF", None) if musik else None
        if ff and "pfad" in ff and (ff.get("pfad") is None or ff.get("fehlt")):
            was = "Programm für Musik (ffmpeg)" if ff.get("pfad") is None else "Musik-Format " + ", ".join(ff.get("fehlt") or [])
            raus.append({"was": was, "seit": time.strftime("%H:%M", time.localtime(PROGRAMM_START)), "s": int(jetzt - PROGRAMM_START)})
        return raus

    # ------------------------------------------------------------------ Vorführ-Modus
    def vorfuehr_setzen(self, an, merken=True):
        """Vorführ-Modus ein oder aus. → True, wenn sich etwas geändert hat."""
        an = bool(an)
        if an == bool(getattr(self, "vorfuehr", False)): return False
        if an:
            self.vorfuehr_vorher = {"gast": self.gast, "quelle": musik.QUELLE if musik else None}
            if getattr(self, "lektion", None): self.lektion_ende(still=True)
        v = getattr(self, "vorfuehr_vorher", {"gast": False, "quelle": None})
        g_ = True if an else bool(v["gast"])
        self.vorfuehr = an
        self.gast = self.mem.gast = g_
        if hasattr(self.mem, "wiki"): self.mem.wiki.gast = g_
        if SEHEN is not None: SEHEN.GAST = g_
        if STIMMEN is not None: STIMMEN.GAST = g_
        if BLICK is not None and hasattr(BLICK, "STILL"): BLICK.STILL[0] = g_      # kein Wortlaut in Journal und Live-Ansicht
        if getattr(self, "alltag", None) is not None: self.alltag.gast = g_
        if musik:
            if an: musik.QUELLE = "archiv" if "archiv" in str(v["quelle"] or "") else "aus"      # yt-dlp nie; freie Musik bleibt, wenn sie eingestellt war
            elif v["quelle"] is not None: musik.QUELLE = v["quelle"]
        # Was während der Vorführung gesagt und mitgehört wurde, soll danach nicht ins Gedächtnis: Verlauf und Mitgehörtes verwerfen
        for nm in ("verlauf", "mitgehoert", "tv", "stimmen_verlauf"):
            if isinstance(getattr(self, nm, None), list): getattr(self, nm).clear()
        self.dialog = None; self.gelesen = None
        print(f"  Vorführ-Modus: {'an (speichert nichts, nutzt kein Gedächtnis, denkt nur lokal, keine Musik über yt-dlp, kein Wortlaut im Protokoll)' if an else 'aus'}", flush=True)
        E("info", "Vorführ-Modus an: Momo speichert nichts" if an else "Vorführ-Modus aus")
        if merken and globals().get("einstellungen"):
            try: globals()["einstellungen"].setzen({"vorfuehr": an})
            except Exception as e: print("  Vorführ-Modus: Einstellung nicht gespeichert:", repr(e)[:80])
        return True

    def vorfuehren(self, text, t_ende=None):
        """Vorführ-Modus per Satz ein- oder ausschalten; im Modus die Vorstellung auf Zuruf. → True, wenn der Satz damit erledigt ist."""
        an = bool(getattr(self, "vorfuehr", False))
        if VORFUEHR_AUS.search(text):
            if not an: return False
            kennt = SEHEN.SICHT.get("person") if SEHEN else None
            if not kennt or kennt == "?":
                print("  Vorführ-Modus: Beenden per Satz abgelehnt (kein bekannter Mensch im Bild)")
                self.sprechen(S_VORFUEHR_NEIN, auftakt="neutral", mensch=text, t_ende=t_ende, woertlich=True); return True
            self.vorfuehr_setzen(False)
            self.sprechen(S_VORFUEHR_AUS, auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True); return True
        if not an and VORFUEHR_AN.search(text) and WECKWORT.search(hoer.norm(text)):
            self.vorfuehr_setzen(True)
            self.sprechen(S_VORFUEHR_AN, auftakt="stolz" if "stolz" in AUSDRUECKE else "freude", mensch=text, t_ende=t_ende, woertlich=True); return True
        if an and VORSTELLEN.search(text):
            self.sprechen(vorfuehr_vorstellung(), auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True); return True
        return False

    # ------------------------------------------------------------------ Vorlesen
    def vorlesen(self, text, t_ende=None):
        """„Momo, lies das vor“, „Was steht auf dem Zettel?“: Text aus dem Kamerabild lesen und vorlesen. → True, wenn der Satz damit erledigt ist."""
        if not LIES.search(text) or KEIN_LIES.search(text): return False
        if not (SEHEN and BILD["da"]):
            print("  Vorlesen: kein Seh-Modell verfügbar"); self.sprechen("Lesen kann ich gerade nicht, ich sehe im Moment nicht genau genug.", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        if not BILD["an"]:                                  # Seh-Modell laden, dabei nicht stumm bleiben
            wechsel = threading.Thread(target=gehirn_wechseln, args=(LLM_BILD,), daemon=True); wechsel.start()
            self.sprechen(wahl(S_LIES), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
            wechsel.join(60)
            if not BILD["an"]: self.sprechen("Das kann ich gerade nicht lesen.", auftakt="verlegen", woertlich=True); return True
        else:
            self.sprechen(wahl(S_LIES), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
        BILD["bild_bis"] = time.monotonic() + BILD_HALTEN
        t0, url = time.monotonic(), kamerabild(LESE_BREITE)
        if not url:
            self.sprechen("Ich bekomme gerade kein Bild von meiner Kamera.", auftakt="verlegen", woertlich=True); return True
        r = None
        try:
            with LOKAL: r = chat_json([{"role": "user", "content": mit_bild(LESE_FRAGE, url)}], LESE_SCHEMA, max_tokens=500)
            M("Bild verstehen (Text lesen)", "Qwen3-VL-4B", "Jetson")
        except Exception as e:
            print("  Vorlesen: Blick nicht möglich:", repr(e)[:120])
        gelesen, sp, lesbar = lese_ergebnis(r)
        wo = "Jetson"
        if lesbar != "ja":                                  # nicht sicher gelesen: dasselbe Bild an den eigenen Server (nicht im Gäste-Modus)
            f2 = self.lesen_fern(url)
            if f2 and f2[0]: gelesen, sp, lesbar = f2; wo = "eigener Server"
        BILD["letzter_blick"] = time.monotonic()
        if not gelesen:
            print(f"  Vorlesen: kein Text erkannt ({time.monotonic() - t0:.1f} s)"); E("sieht", "sollte vorlesen, erkennt aber keinen Text")
            self.sprechen("Ich erkenne dort keinen Text. Halt ihn bitte näher und ruhig vor meine Kamera.", auftakt="verwirrt", woertlich=True); return True
        kurz, weiter = lese_kuerzen(gelesen)
        print(f"  Vorlesen ({wo}, {time.monotonic() - t0:.1f} s, {SPRACH_NAME.get(sp, sp)}, lesbar: {lesbar}, {len(gelesen.split())} Wörter): {kurz[:160]}")
        E("sieht", f"liest vor, was vor der Kamera steht ({len(gelesen.split())} Wörter, {wo})")
        self.gelesen = (gelesen, sp, time.time())
        nach = (" Der Text geht noch weiter." if weiter else "") + (" Den Rest konnte ich nicht sicher lesen." if lesbar == "teilweise" else "")
        if sp == "de" or (sp == "vi" and not self.kann_vi()) or (sp != "vi" and sp not in SYSTEM_SPRACHE):
            self.sprechen("Da steht: " + zahlen_ausschreiben(kurz) + nach, auftakt="neugierig", woertlich=True)
        else:
            self.sprechen("Da steht:", auftakt="neugierig", woertlich=True)
            self.sag_in(kurz, sp)
            if nach: self.sprechen(nach.strip(), woertlich=True)
        self.tat = ("Du hast eben vorgelesen, was vor deiner Kamera stand", time.time())      # ohne den Wortlaut: fremder Text soll nicht als Anweisung in die Lage geraten
        return True

    def lesen_fern(self, url):
        """Das eigene Seh-Modell konnte den Text nicht sicher lesen: dasselbe Bild an den EIGENEN Server (wie bild_nachfragen). → (Text, Sprache, lesbar) oder None."""
        q = None if self.gast else fern_gehirn()
        if not (BILD_FERN and q and url) or time.monotonic() < FERN.get("ohne_bild", 0.0): return None
        n = [{"role": "user", "content": mit_bild(LESE_FRAGE + " Antworte nur mit einem JSON-Objekt mit den Feldern text, sprache, lesbar.", url)}]
        try:
            with _fern_anfrage(q, {"messages": n, "temperature": 0.1, "max_tokens": 700, "stream": False, "chat_template_kwargs": {"enable_thinking": False}}, 25) as r:
                je = json.loads(r.read().decode())
            roh = je["choices"][0]["message"].get("content") or ""
            if isinstance(roh, list): roh = " ".join(x.get("text", "") for x in roh if isinstance(x, dict))
            roh = re.sub(r"<think>.*?</think>", "", roh, flags=re.S)
            ue = je.get("usage") or {}
            ST(q.get("MODELL"), f"Server {q.get('NAME')}", ue.get("prompt_tokens"), ue.get("completion_tokens"), [{"role": "user", "content": "Text lesen [Bild]"}], roh)
            a, e = roh.find("{"), roh.rfind("}")
            erg = lese_ergebnis(json.loads(roh[a:e + 1])) if 0 <= a < e else ("", "de", "nein")
            E("sieht", f"Bild zum Lesen an den eigenen Server {q.get('NAME')}, weil das eigene Seh-Modell den Text nicht sicher lesen konnte")
            M("Bild verstehen (Text lesen, zweiter Blick)", str(q.get("MODELL", "?")), f"Server {q.get('NAME')}")
            return erg
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError) and e.code in (400, 404, 415, 422): FERN["ohne_bild"] = time.monotonic() + 3600
            print(f"  Vorlesen: Bild an den eigenen Server nicht möglich ({repr(e)[:100]})"); return None

    # ------------------------------------------------------------------ Unterricht
    def lern_person(self):
        """Für wen gilt der Lernstand? Die erkannte Stimme, sonst der bekannte Mensch im Bild. Im Gäste-Modus niemand."""
        if self.gast: return None
        if getattr(self, "letzte_konsole", False): return konsole_person()
        wer = Momo.stimme_jetzt(self) if (not mehrere_im_raum() or stimme_deutlich()) else None
        if not wer: wer = SEHEN.SICHT.get("person") if SEHEN else None
        return wer if wer and wer != "?" else None

    def stimme_vorschlag(self):
        """Wessen Stimme war es vermutlich? Ein bekannter Name, wenn die Stimme knapp unter der Grenze lag (STIMME_KNAPP), sonst None."""
        if self.gast or not STIMMEN: return None
        l_ = getattr(STIMMEN, "LETZTER", None) or {}
        n_, w_ = l_.get("name"), float(l_.get("wert") or 0.0)
        bekannt = {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])}
        if not n_ or n_ not in bekannt or time.time() - float(l_.get("t") or 0) > 15: return None
        return n_ if w_ >= float(getattr(STIMMEN, "GLEICH", 0.55)) - STIMME_KNAPP else None

    def lern_sichern(self):
        """Zwischenstand der laufenden Stunde in den Lernstand (nach jedem Schritt, damit ein Neustart nichts verliert)."""
        L = getattr(self, "lektion", None)
        if L and LERNSTAND and L.get("wer"):
            try: LERNSTAND.stunde_merken(L["wer"], L["fach"], wdh=L.get("wdh_fertig", 0), richtig=L["richtig"], falsch=L["falsch"])
            except Exception as e: print("  Lernstand:", repr(e)[:100])

    def lektion_takt(self):
        """Aus dem Lebens-Takt: zehn Minuten kein Satz in der Stunde → die Stunde endet und wird gespeichert."""
        L = getattr(self, "lektion", None)
        if L and unterricht and time.monotonic() - L["t"] > unterricht.PAUSE_AUS_S:
            print("  Unterricht: beendet (zehn Minuten kein Satz)", flush=True); self.lektion_ende(still=True)

    def lernstand_auskunft(self, text):
        """„Wann war unser letzter Unterricht?“, „Was habe ich gelernt?“, „Was hat Paul gelernt?“ → Satz oder None."""
        if not (unterricht and LERNSTAND) or not unterricht.LERN_FRAGE.search(text): return None
        if self.gast: return "Im Gäste-Modus sage ich nichts über den Unterricht."
        ich = self.lern_person() or Momo.stimme_vorschlag(self)
        bekannte = set(getattr(SEHEN, "namen", list)() if SEHEN else []) | {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])} | ({BESITZER} if BESITZER else set())
        andere = next((b for b in bekannte if b != ich and re.search(r"\b" + re.escape(b) + r"\b", text, re.I)), None)
        if andere:
            if not ich: return "Ich erkenne dich gerade nicht. Wer fragt denn?"      # über andere nur für jemanden, den Momo kennt
            return unterricht.auskunft(andere, LERNSTAND.alle(andere), du=False)
        if not ich: return "Ich erkenne dich gerade nicht. Sag mir deinen Namen, zum Beispiel: Momo, was hat Paul gelernt?"
        return unterricht.auskunft(ich, LERNSTAND.alle(ich), du=True)

    def unterrichten(self, text, t_ende=None):
        """Eine Stunde beginnen, fortsetzen oder beenden (unterricht.py). → True, wenn der Satz damit erledigt ist."""
        if not (unterricht and UNTERRICHT_AN): return False
        L = getattr(self, "lektion", None)
        if L and time.monotonic() - L["t"] > unterricht.PAUSE_AUS_S:
            print("  Unterricht: beendet (zehn Minuten kein Satz)"); self.lektion_ende(still=True); L = None
        if L: Momo.lern_sichern(self)
        if not L:
            fach = unterricht.will_unterricht(text)
            return self.lektion_start(fach, text, t_ende) if fach else False
        if unterricht.ENDE.search(text): self.lektion_ende(text=text, t_ende=t_ende); return True      # „genug gelernt“, „das reicht für heute“
        if RUHE.search(text) or (LIES.search(text) and not KEIN_LIES.search(text)):      # „sei still“ und „lies das vor“ gelten auch in der Stunde
            if RUHE.search(text): self.lektion_ende(still=True)
            return False
        L["t"] = time.monotonic()
        if L.get("frage_wer"):                          # Antwort auf „Mit wem lerne ich gerade?“ / „Lerne ich mit dir, Tom?“
            v_ = L.get("vorschlag")
            if v_ and NEIN.search(text) and not self.lern_wer_antwort(text):
                L["vorschlag"] = None; print(f"  Unterricht: nicht {v_}, Momo fragt nach dem Namen")
                self.sprechen(S_LERN_WER, auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
            w_ = self.lern_wer_antwort(text) or (v_ if v_ and JA.search(text) else None) or self.lern_person()
            fach_, start_ = L["fach"], L.get("start_text", "")
            print(f"  Unterricht: lernt mit {w_ or 'unbekannt (nichts wird gespeichert)'}")
            if not w_: self.sprechen(S_LERN_WER_FREMD, auftakt="neugierig", woertlich=True)
            return self.lektion_mit(fach_, w_, start_, t_ende)
        if not L["wer"]:                               # erst während der Stunde erkannt: ab jetzt gilt der Stand dieses Menschen
            w_ = self.lern_person()
            if w_:
                L["wer"] = w_; st_ = LERNSTAND.holen(w_, L["fach"]) if LERNSTAND else {}
                if LERNSTAND:
                    LERNSTAND.stunde_beginn(w_, L["fach"])
                    if L["niveau"]: LERNSTAND.setzen(w_, L["fach"], niveau=L["niveau"])
                    if L["neu"]: LERNSTAND.gelernt(w_, L["fach"], L["neu"])
                print(f"  Unterricht: jetzt für {w_} (bisher {int(st_.get('stunden', 0))} Stunde(n), {len(st_.get('gelernt', []))} Wörter)")
        f2 = unterricht.will_unterricht(text)
        if f2 and f2 != L["fach"]: self.lektion_ende(still=True); return self.lektion_start(f2, text, t_ende)
        sprache = L["fach"] in unterricht.SPRACHEN
        worte_ = unterricht.eigene_worte(text, L["fach"], getattr(hoer, "ZIEL", ""), self.lern_gehoert(text, L["fach"])) if sprache else 0
        if L.get("frage_niveau"):
            n_ = unterricht.niveau_aus(text)
            if sprache and not n_ and worte_ < unterricht.FREI_MITTEL and not L.get("einstufen"):
                L["einstufen"] = True
                self.sprechen(S_EINSTUFEN.format(fach=unterricht.FAECHER[L["fach"]]), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); L["t"] = time.monotonic(); return True
            L["niveau"] = unterricht.niveau_neu(n_ or "anfaenger", text, worte_) if sprache else n_ or "anfaenger"
            if worte_ >= unterricht.FREI_MITTEL: L["probe"] = text
            if L["fach"] in ("rechnen", "lesen") and L["niveau"] == "muttersprache": L["niveau"] = "fortgeschritten"
            L["frage_niveau"] = False; L["tempo"] = unterricht.tempo_fuer(L["niveau"])
            if LERNSTAND and L["wer"]: LERNSTAND.setzen(L["wer"], L["fach"], niveau=L["niveau"])
            print(f"  Unterricht: Niveau {L['niveau']}" + (f", Tempo {L['tempo']}" if sprache else "")); E("info", f"Unterricht {unterricht.FAECHER[L['fach']]}: Niveau {unterricht.NIVEAU_NAME[L['niveau']]}")
            st_ = L.get("stand_vorher") or {}
            return self.lektion_los(text, t_ende, mensch=text, weiter=int(st_.get("stunden", 0)) > 0 or bool(st_.get("gelernt")), stand=st_)
        if sprache and (unterricht.LANGSAMER.search(text) or unterricht.SCHNELLER.search(text)):
            L["tempo"] = unterricht.tempo_aendern(L["tempo"], -1 if unterricht.LANGSAMER.search(text) else 1)
            if LERNSTAND and L["wer"]: LERNSTAND.setzen(L["wer"], L["fach"], tempo=L["tempo"])
            print(f"  Unterricht: Tempo {L['tempo']}")
            self.sprechen("Gut, ich spreche langsamer." if unterricht.LANGSAMER.search(text) else "Gut, ich spreche schneller.", mensch=text, t_ende=t_ende, woertlich=True)
            if L.get("zuletzt"): self.lektion_sagen([x for x in L["zuletzt"] if x[2]] or L["zuletzt"])
            return True
        if sprache and L.get("zuletzt") and unterricht.NOCHMAL.search(text) and len(text.split()) <= 5:
            self.lektion_sagen([x for x in L["zuletzt"] if x[2]] or L["zuletzt"]); return True
        if L["fach"] == "rechnen": return self.lektion_rechnen(text, t_ende)
        if sprache: self.lern_niveau(text, worte_)
        if L.get("wdh") and L["wdh_i"] < len(L["wdh"]): return self.wdh_versuch(text)
        return self.lektion_gehirn(text, t_ende)

    def lern_gehoert(self, text, fach):
        """In welcher Sprache der Satz war: laut Spracherkennung, beim Englischen auch am Text (getippt oder als Deutsch gehört)."""
        if hoer.deutsch_belegt(text) if hasattr(hoer, "deutsch_belegt") else False: return "de"
        if fach == "en" and hasattr(hoer, "englisch_belegt") and hoer.englisch_belegt(text): return "en"
        return getattr(hoer, "LETZTE", {}).get("sprache") or "de"

    def lern_niveau(self, text, worte):
        """Niveau nach jedem Satz nachführen (unterricht.niveau_neu). Nach oben, auch mehrere Stufen, erst nach einer kurzen Probe."""
        L = self.lektion; alt = L["niveau"]; P = L.get("pruefung")
        if P: return self.lern_probe(text, P)
        if worte >= 3: L["reihe"] = L.get("reihe", 0) + 1
        neu = unterricht.niveau_neu(alt, text, worte, L.get("reihe", 0))
        if neu == alt: return
        if unterricht.NIVEAUS.index(neu) < unterricht.NIVEAUS.index(alt):
            self.lern_stufe(neu); L["wechsel"] = "[Das war zu schwer. Ab jetzt gilt die leichtere Stufe oben. Mach freundlich mit etwas Leichterem weiter.]"; return
        gewuenscht = unterricht.niveau_neu(alt, text, 0) != alt          # „zu einfach“, „sprich Englisch mit mir“: Probe sofort
        if L["saetze"] < L.get("pruef_ab", 0) and not gewuenscht: return
        L["pruefung"] = {"ziel": neu, "nr": 1, "von": unterricht.probe_fragen(alt, neu), "gut": [], "frage": ""}
        L["wdh"] = []                                  # die fälligen Wörter bleiben in den Karteikarten fällig
        L["wechsel"], L["ansage"] = unterricht.probe_hinweis(1), unterricht.PROBE_START
        print(f"  Unterricht: Probe für {alt} → {neu} ({worte} eigene Wörter), {L['pruefung']['von']} Frage(n)")

    def lern_probe(self, text, P):
        """Antwort auf eine Frage der Probe. Alle bestanden: Aufstieg aufs Ziel; nur für Grundkenntnisse gereicht: dorthin; sonst bleibt die Stufe."""
        L = self.lektion; alt = L["niveau"]; stufen = unterricht.NIVEAUS
        w = unterricht.probe_worte(text, L["fach"], P["frage"], self.lern_gehoert(text, L["fach"]))
        passt = w >= unterricht.PROBE_WORTE["mittel"] and not unterricht.ZU_SCHWER.search(text) and self.lern_urteil(P["frage"], text)
        P["gut"].append(0 if not passt else 2 if w >= unterricht.PROBE_WORTE["fortgeschritten"] else 1)
        print(f"  Unterricht: Probe, Frage {P['nr']} von {P['von']}: {w} Wörter, {'passt' if passt else 'reicht nicht'}")
        if passt and P["nr"] < P["von"]:
            P["nr"] += 1; L["wechsel"] = unterricht.probe_hinweis(P["nr"]); return
        L["pruefung"] = None; L["reihe"] = 0
        erreicht = min(P["gut"]); ziel = stufen.index(P["ziel"])
        neu = ziel if erreicht >= min(ziel, 2) else max(stufen.index(alt), erreicht)
        if neu > stufen.index(alt):
            self.lern_stufe(stufen[neu]); L["ansage"] = unterricht.PROBE_GESCHAFFT[stufen[neu]].format(fach=unterricht.FAECHER[L["fach"]])
            L["wechsel"] = "[Die Probe ist bestanden, das ist schon gesagt. Ab jetzt gilt die Stufe oben. Geh auf die Antwort ein und mach auf dieser Stufe weiter.]"; return
        L["pruef_ab"] = L["saetze"] + unterricht.PROBE_PAUSE; L["ansage"] = unterricht.PROBE_NOCH_NICHT
        L["wechsel"] = "[Die Probe war noch zu schwer, das ist schon gesagt. Tadle nicht. Hilf in einem kurzen Satz bei der letzten Frage und mach auf der Stufe oben weiter.]"
        print(f"  Unterricht: Probe nicht bestanden, es bleibt bei {alt}")

    def lern_urteil(self, frage, antwort):
        """Passt die Antwort zur Frage der Probe? Das große Gehirn sagt ja oder nein; antwortet es nicht, zählen nur die Wörter."""
        fg = fern_gehirn()
        if not fg or not frage: return True
        try:
            with _fern_anfrage(fg, {"messages": unterricht.probe_urteil(self.lektion["fach"], frage, antwort), "temperature": 0.0, "max_tokens": 5, "stream": False,
                                    "chat_template_kwargs": {"enable_thinking": False}}, 6) as r:
                return not re.match(r"\W*nein\b", json.loads(r.read().decode())["choices"][0]["message"].get("content") or "", re.I)
        except Exception as e:
            print("  Unterricht, Probe:", repr(e)[:100]); return True

    def lern_stufe(self, neu):
        """Neue Stufe setzen: Tempo, Übungswort und Lernstand mitnehmen."""
        L = self.lektion; alt = L["niveau"]
        eigen = (LERNSTAND.holen(L["wer"], L["fach"]) if LERNSTAND and L["wer"] else {}).get("tempo")
        L["niveau"], L["tempo"], L["reihe"], L["versuche"] = neu, unterricht.tempo_fuer(neu, eigen), 0, {}
        if hasattr(hoer, "ZIEL"): hoer.ZIEL = ""
        if LERNSTAND and L["wer"]: LERNSTAND.setzen(L["wer"], L["fach"], niveau=neu)
        print(f"  Unterricht: Niveau {alt} → {neu}, Tempo {L['tempo']}"); E("info", f"Unterricht {unterricht.FAECHER[L['fach']]}: Niveau {unterricht.NIVEAU_NAME[neu]}")

    def lektion_start(self, fach, text, t_ende=None):
        name = unterricht.FAECHER[fach]
        if fach == "vi" and not self.kann_vi():
            self.sprechen(S_VI_FEHLT[0], auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        if fach != "rechnen" and (self.gast or fern_gehirn() is None):
            print(f"  Unterricht {name}: nicht möglich ({'Gäste-Modus' if self.gast else 'das große Gehirn ist nicht erreichbar'})")
            self.sprechen(f"{name} kann ich gerade nicht unterrichten. Rechnen üben geht aber.", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        wer = self.lern_person()
        if not wer and not self.gast and LERNSTAND:      # A: mit wem? erst fragen, dann Stand holen
            v_ = Momo.stimme_vorschlag(self)             # ohne Gesicht: Stimme knapp unter der Grenze → nachfragen statt raten
            self.lektion = {"fach": fach, "wer": None, "frage_wer": True, "vorschlag": v_, "start_text": text, "t": time.monotonic(), "verlauf": [], "neu": [],
                            "niveau": None, "tempo": 1.0, "richtig": 0, "falsch": 0, "saetze": 0}
            self.dialog = None
            print(f"  Unterricht: {name} – wer lernt? Momo fragt" + (f" (Stimme knapp: {v_}?)" if v_ else ""))
            self.sprechen(S_LERN_WER_STIMME.format(name=v_) if v_ else S_LERN_WER, auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
        return self.lektion_mit(fach, wer, text, t_ende)

    def lern_wer_antwort(self, text):
        """Antwort auf „Mit wem lerne ich gerade?“ → bekannter Name oder None. Nur Menschen, die Momo schon kennt (Gesicht oder Stimme
        gespeichert, mit Einwilligung); einen neuen Namen speichert der Unterricht nicht."""
        bekannte = set(getattr(SEHEN, "namen", list)() if SEHEN else []) | {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])} | ({BESITZER} if BESITZER else set())
        kand = vorstellung(text) or next((w for w in re.findall(r"[^\W\d_]{2,}", text) if w[:1].isupper() and w.lower() not in KEIN_NAME), None)
        return next((b for b in bekannte if kand and b.lower() == kand.lower()), None)

    def lektion_mit(self, fach, wer, text, t_ende=None):
        """Stunde für wer beginnen (wer kann None sein: dann wird nichts gespeichert)."""
        name = unterricht.FAECHER[fach]
        if LERNSTAND and wer:
            LERNSTAND.offene_abschliessen()              # eine nie beendete Stunde (Neustart, Strom weg) zählt mit ihrem letzten Schritt
            stand = LERNSTAND.holen(wer, fach)           # Stand vor dieser Stunde (für den Rückblick)
            LERNSTAND.stunde_beginn(wer, fach)
        else: stand = {}
        niveau = (unterricht.niveau_aus(text) if NIVEAU_IM_START.search(text) else None) or stand.get("niveau")
        if fach in ("rechnen", "lesen") and niveau == "muttersprache": niveau = "fortgeschritten"
        self.lektion = L = {"fach": fach, "wer": wer, "niveau": niveau, "tempo": unterricht.tempo_fuer(niveau, stand.get("tempo")), "t": time.monotonic(), "verlauf": [], "neu": [],
                            "richtig": 0, "falsch": 0, "folge": 0, "versuch": 0, "aufgabe": None, "zuletzt": None, "saetze": 0, "frage_niveau": niveau is None,
                            "wdh": [], "wdh_i": 0, "wdh_n": 0, "wdh_fertig": 0, "versuche": {}, "stand_vorher": stand}
        self.dialog = None
        if fach in unterricht.SPRACHEN and fach != "de" and hasattr(hoer, "AKTIV"): hoer.AKTIV = fach   # Antworten in der Zielsprache verstehen (24.11.: alle Sprachen)
        if fach == "vi" and getattr(self.stimme, "vi", None): self.stimme.vi.vorwaermen()
        print(f"  Unterricht: {name} für {wer or 'jemanden ohne Namen (nichts wird gespeichert)'}, Niveau {niveau or 'noch offen'}, bisher {int(stand.get('stunden', 0))} Stunde(n)")
        E("info", f"Unterricht an: {name}" + (f" für {wer}" if wer else ""))
        if niveau is None:
            self.sprechen(S_NIVEAU_FRAGE["sprache" if fach in unterricht.SPRACHEN else fach].format(fach=name), auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True)
            L["t"] = time.monotonic(); return True
        weiter_ = int(stand.get("stunden", 0)) > 0 or bool(stand.get("gelernt"))
        if LERNSTAND and wer: LERNSTAND.setzen(wer, fach, niveau=niveau)
        return self.lektion_los(text, t_ende, mensch=text, weiter=weiter_, stand=stand)

    def lektion_los(self, text, t_ende=None, mensch=None, weiter=False, stand=None):
        """Der erste Schritt der Stunde, nachdem das Niveau feststeht."""
        L = self.lektion; name = unterricht.FAECHER[L["fach"]]
        bisher_ = (" " + unterricht.rueckblick(L["fach"], stand or {})) if weiter and (stand or {}) else ""
        an_ = f", {L['wer']}" if L.get("wer") else ""
        kopf = (f"Schön{an_}, weiter mit {name}.{bisher_}" if weiter else f"Gut{an_}, dann los mit {name}.") + " Sag „genug gelernt“, wenn du aufhören willst."
        gel_ = [x for x in unterricht.faellig(stand or {}, n=WDH_MAX) if "=" in x] or [x for x in (stand or {}).get("gelernt", []) if "=" in x][-WDH_MAX:]
        if weiter and gel_ and L["fach"] in unterricht.SPRACHEN:      # B: zuerst wiederholen, wo wir stehen geblieben sind, dann weiter
            L["wdh"], L["wdh_i"], L["wdh_n"] = gel_[-WDH_MAX:], 0, 0
            print(f"  Unterricht: Wiederholung von {len(L['wdh'])} Wörtern: {'; '.join(L['wdh'])}")
            self.sprechen(kopf + " Zuerst wiederholen wir.", auftakt="freude", mensch=mensch, t_ende=t_ende, woertlich=True)
            self.wdh_sagen(); L["t"] = time.monotonic(); return True
        if L["fach"] == "rechnen":
            L["aufgabe"] = unterricht.aufgabe(L["niveau"]); L["versuch"] = 0
            self.sprechen(kopf + " " + L["aufgabe"][0], auftakt="freude", mensch=mensch, t_ende=t_ende, woertlich=True)
            L["t"] = time.monotonic(); return True
        self.sprechen(kopf, auftakt="freude", mensch=mensch, t_ende=t_ende, woertlich=True)
        if L.get("probe"): return self.lektion_gehirn(L.pop("probe"), None)      # hat schon etwas in der Zielsprache erzählt: darauf eingehen
        return self.lektion_gehirn("(Die Stunde beginnt jetzt. Fang mit dem ersten kleinen Schritt an.)", None)

    def lektion_rechnen(self, text, t_ende=None):
        L = self.lektion
        if not L.get("aufgabe"): L["aufgabe"] = unterricht.aufgabe(L["niveau"]); L["versuch"] = 0
        frage, ergebnis, loesung = L["aufgabe"]
        z = unterricht.zahl_aus(text)
        def naechste(vor, aus="freude"):
            L["aufgabe"] = unterricht.aufgabe(L["niveau"]); L["versuch"] = 0; L["saetze"] += 1
            self.sprechen((vor + " " if vor else "") + L["aufgabe"][0], auftakt=aus, mensch=text, t_ende=t_ende, woertlich=True); L["t"] = time.monotonic()
        if z is None:
            if unterricht.WEISS_NICHT.search(text): L["falsch"] += 1; L["folge"] = min(L["folge"], 0) - 1; naechste(loesung, "mitfuehlend" if "mitfuehlend" in AUSDRUECKE else "neutral")
            elif L["versuch"] >= 2: L["falsch"] += 1; naechste(loesung, "neutral")
            else:
                L["versuch"] += 1
                self.sprechen(("" if unterricht.NOCHMAL.search(text) else "Ich habe keine Zahl gehört. ") + frage, mensch=text, t_ende=t_ende, woertlich=True); L["t"] = time.monotonic()
            return True
        if z == ergebnis:
            L["richtig"] += 1; L["folge"] = max(L["folge"], 0) + 1
            vor = wahl(S_LOB)
            if L["folge"] >= 5 and unterricht.niveau_schritt(L["niveau"], 1) != L["niveau"]:
                L["niveau"] = unterricht.niveau_schritt(L["niveau"], 1); L["folge"] = 0; vor += " Das klappt richtig gut, ich mache es etwas schwerer."
                if LERNSTAND and L["wer"]: LERNSTAND.setzen(L["wer"], "rechnen", niveau=L["niveau"])
                print(f"  Unterricht Rechnen: fünf richtig in Folge → Niveau {L['niveau']}")
            naechste(vor); return True
        if L["versuch"] == 0:
            L["versuch"] = 1
            self.sprechen("Noch nicht ganz. Versuch es noch einmal: " + frage, auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True); L["t"] = time.monotonic(); return True
        L["falsch"] += 1; L["folge"] = min(L["folge"], 0) - 1
        vor = loesung
        if L["folge"] <= -3 and unterricht.niveau_schritt(L["niveau"], -1) != L["niveau"]:
            L["niveau"] = unterricht.niveau_schritt(L["niveau"], -1); L["folge"] = 0; vor += " Ich mache es etwas leichter."
            if LERNSTAND and L["wer"]: LERNSTAND.setzen(L["wer"], "rechnen", niveau=L["niveau"])
            print(f"  Unterricht Rechnen: drei falsch in Folge → Niveau {L['niveau']}")
        naechste(vor, "neutral"); return True

    def wdh_sagen(self, vorsatz=None):
        """Das nächste Wort der Wiederholung vorsprechen: „Weißt du noch? xin chào heißt Hallo. Sprich nach: xin chào“."""
        L = self.lektion; wort, bed = [x.strip() for x in L["wdh"][L["wdh_i"]].split("=", 1)]
        fach = L["fach"]
        self.lektion_sagen(([("de", vorsatz, False)] if vorsatz else []) + [("de", "Weißt du noch?", False), (fach, wort, True), ("de", f"heißt {bed}. Sprich nach:", False), (fach, wort, True)])

    def wdh_versuch(self, text):
        """Ein Versuch in der Wiederholung: richtig (ab 70 % der Buchstaben) oder nach drei Versuchen weiter zum nächsten Wort."""
        L = self.lektion; wort = L["wdh"][L["wdh_i"]].split("=", 1)[0].strip()
        a = unterricht.aussprache([text] + list(getattr(hoer, "LETZTE", {}).get("versuche") or []), wort)
        L["wdh_n"] += 1
        ok = bool(a and a["naehe"] >= unterricht.AUSSPRACHE_RICHTIG)
        print(f"  Wiederholung „{wort}“: Versuch {L['wdh_n']}" + (f", „{a['text']}“ {round(a['naehe'] * 100)} % gleich" if a else "") + (" – richtig" if ok else ""))
        if not ok and L["wdh_n"] < VERSUCHE_MAX:
            self.lektion_sagen([("de", "Fast. Noch einmal:", False), (L["fach"], wort, True)]); return True
        L["richtig" if ok else "falsch"] += 1; L["wdh_fertig"] = L.get("wdh_fertig", 0) + 1
        if LERNSTAND and L.get("wer"):
            k_ = LERNSTAND.karte(L["wer"], L["fach"], wort, ok)
            print(f"  Karteikarte „{wort}“: Stufe {k_.get('stufe')}, wieder fällig {unterricht.wann(k_.get('faellig', time.time()), uhr=False)}")
        Momo.lern_sichern(self)
        vors = ("Richtig." if ok else "Gut, das üben wir später noch einmal.")
        L["wdh_i"] += 1; L["wdh_n"] = 0
        if L["wdh_i"] < len(L["wdh"]): self.wdh_sagen(vors); return True
        L["wdh"] = []
        print("  Unterricht: Wiederholung fertig, weiter mit Neuem")
        return self.lektion_gehirn(f"({vors} Die Wiederholung ist fertig. Mach jetzt mit einem neuen Wort weiter, das zum bisher Gelernten passt.)", None)

    def lektion_gehirn(self, text, t_ende=None):
        """Sprach- oder Lese-Stunde: der Satz geht mit der Unterrichts-Anweisung an das große Gehirn; die Antwort wird in Teilen gesprochen."""
        L = self.lektion
        fg = None if self.gast else fern_gehirn()
        if not fg:
            print("  Unterricht: das große Gehirn ist nicht erreichbar, die Stunde endet")
            self.lektion_ende(still=True)
            self.sprechen("Ich komme mit dem Unterricht gerade nicht weiter. Wir machen später weiter.", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        stand = LERNSTAND.holen(L["wer"], L["fach"]) if (LERNSTAND and L["wer"]) else {}
        if not L["wer"]: stand = {"gelernt": L["neu"]}
        ziel_ = getattr(hoer, "ZIEL", "") if L["fach"] in unterricht.SPRACHEN else ""
        if not unterricht.ist_versuch(text, ziel_): ziel_ = ""      # ein eigener Satz ist kein misslungenes Übungswort
        a_ = unterricht.aussprache([text] + list(getattr(hoer, "LETZTE", {}).get("versuche") or []), ziel_) if ziel_ else None
        hinw_ = unterricht.aussprache_hinweis(a_, ziel_) + L.pop("wechsel", "")
        P = L.get("pruefung"); stufe_ = P["ziel"] if P else L["niveau"]       # in der Probe fragt er auf der Stufe, die er prüft
        if ziel_ and a_ is not None:
            v_ = L.setdefault("versuche", {}); v_[ziel_] = v_.get(ziel_, 0) + 1
            if v_[ziel_] >= VERSUCHE_MAX and a_["naehe"] < unterricht.AUSSPRACHE_RICHTIG:
                hinw_ += f" [Das ist schon der {v_[ziel_]}. Versuch an diesem Wort: lobe den Versuch und mach mit dem nächsten Wort weiter, wir üben es später noch einmal.]"
        if a_: print(f"  Aussprache: „{a_['text']}“ ↔ „{ziel_}“ {round(a_['naehe'] * 100)} % gleich" + (f", Töne {a_['toene'][0]}/{a_['toene'][1]}" if a_["toene"] else ""))
        n = [{"role": "system", "content": unterricht.system(L["fach"], L["wer"], stufe_, stand)}] + L["verlauf"][-16:] + [{"role": "user", "content": (text + "\n" + hinw_) if hinw_ else text}]
        roh, t0 = "", time.monotonic()
        with self.denkt:
            E("zustand", "denkt"); self.g.zeige("denkt", 200, immer=True)
            try:
                with _fern_anfrage(fg, {"messages": n, "temperature": 0.6, "max_tokens": UNTERRICHT_TOKEN, "stream": False, "chat_template_kwargs": {"enable_thinking": False}}, 25) as r:
                    je = json.loads(r.read().decode())
                roh = je["choices"][0]["message"].get("content") or ""
                ue = je.get("usage") or {}
                ST(fg.get("MODELL"), f"Server {fg.get('NAME')}", ue.get("prompt_tokens"), ue.get("completion_tokens"), n, roh)
                M("Unterricht", str(fg.get("MODELL", "?")), f"Server {fg.get('NAME')}")
            except Exception as e:
                print("  Unterricht:", repr(e)[:120])
        stuecke, neu = unterricht.teile(roh, L["fach"])
        if L["fach"] in unterricht.SPRACHEN and L["fach"] != "de" and stufe_ in ("fortgeschritten", "muttersprache") and hasattr(hoer, "deutsch_belegt"):
            # Im Gespräch lässt das Gehirn die Marken manchmal weg: ohne deutsches Wort ist der Teil Zielsprache, sonst spräche ihn die deutsche Stimme
            stuecke = [(L["fach"], s, True) if sp == "de" and len(s.split()) >= 3 and not hoer.deutsch_belegt(s) else (sp, s, z) for sp, s, z in stuecke]
        if L["fach"] == "vi" and stuecke: stuecke = unterricht.toene_einfuegen(stuecke, neu)     # Töne aus den Tonzeichen, nicht vom Gehirn
        if not stuecke:
            self.sprechen("Das habe ich gerade nicht hinbekommen. Sag es bitte noch einmal.", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); L["t"] = time.monotonic(); return True
        L["verlauf"] += [{"role": "user", "content": text}, {"role": "assistant", "content": roh.strip()}]
        L["neu"] += [x for x in neu if x not in L["neu"]]; L["saetze"] += 1; L["zuletzt"] = stuecke
        if P: P["frage"] = " ".join(s for _, s, z in stuecke if z) or unterricht.klartext(stuecke)
        if L.get("ansage"): stuecke = [("de", L.pop("ansage"), False)] + stuecke
        if LERNSTAND and L["wer"] and neu: LERNSTAND.gelernt(L["wer"], L["fach"], neu)
        print(f"  Unterricht {unterricht.FAECHER[L['fach']]} ({time.monotonic() - t0:.1f} s" + (f", neu: {'; '.join(neu)}" if neu else "") + ")")
        self.lektion_sagen(stuecke, t_ende)
        return True

    def lektion_sagen(self, stuecke, t_ende=None):
        """Die Teile einer Unterrichts-Antwort sprechen: Deutsch in normalem Tempo, die Zielsprache mit ihrer Stimme im Tempo des Lernenden."""
        L = self.lektion or {}
        if L.get("fach") in unterricht.SPRACHEN and hasattr(hoer, "ZIEL"):      # das zuletzt vorgesprochene Wort: Vorgabe fürs Hören des Versuchs
            hoer.ZIEL = "" if L.get("pruefung") else next((s for sp, s, z in reversed(stuecke) if z), hoer.ZIEL)      # eine Probefrage spricht niemand nach
        with self.denkt:
            text = unterricht.klartext(stuecke)
            self.aktiv, self.t_ton = time.monotonic(), None
            print(f"Momo: {text}", flush=True)
            E("zustand", "spricht"); E("antwort", text)
            if self.stimme and not self.nur_text():
                self.in_antwort, self.rede_ausdruck, self.rede_geste = True, "spricht", None
                try:
                    for sp, satz, ziel in stuecke:
                        self.stimme.rede_sprache = sp if (sp in SYSTEM_SPRACHE or sp == "vi") else "de"
                        self.stimme.lehr_tempo = L.get("tempo", 1.0) if ziel else 1.0
                        self.stimme.sprich(in_saetze(satz), self.spricht, self._auftakt)
                finally:
                    self.in_antwort = False; self.stimme.lehr_tempo = 1.0; self.stimme.rede_sprache = "de"
            self.letzte = self.aktiv = self.letzte_mensch = time.monotonic()
            if self.lektion: self.lektion["t"] = time.monotonic()
            E("zustand", "hört zu")

    def lektion_ende(self, text=None, t_ende=None, still=False):
        """Die Stunde beenden: zählen, Hör-Sprache und Tempo zurück, auf Wunsch ein Abschluss-Satz."""
        L, self.lektion = self.lektion, None
        if not L: return
        if hasattr(hoer, "AKTIV"): hoer.AKTIV = self.rede_sprache if getattr(self, "sprache_fest", False) else "de"
        if hasattr(hoer, "ZIEL"): hoer.ZIEL = ""
        if self.stimme is not None: self.stimme.lehr_tempo = 1.0
        name = unterricht.FAECHER[L["fach"]]
        n = int(L["richtig"]) + int(L["falsch"])
        if LERNSTAND and L["wer"]:
            self.lektion = L; Momo.lern_sichern(self); self.lektion = None
            if n or L["saetze"]: LERNSTAND.stunde(L["wer"], L["fach"])
            else: LERNSTAND.stunde_verwerfen(L["wer"], L["fach"])
        if L["wer"] and (n or L["saetze"]): self.erlebnis(f"haben wir {name} geübt", L["wer"])
        print(f"  Unterricht {name}: aus" + (f" ({L['richtig']} von {n} Aufgaben richtig)" if L["fach"] == "rechnen" else f" ({len(L['neu'])} neu gelernt)"))
        E("info", f"Unterricht aus: {name}")
        if still: return
        if L["fach"] == "rechnen":
            satz = ("Okay, wir hören auf. Bis zum nächsten Mal." if n < 2 else
                    f"Gut gemacht. Du hast {'eine' if L['richtig'] == 1 else 'keine' if L['richtig'] == 0 else zahl_wort(str(L['richtig']))} von {zahl_wort(str(n))} Aufgaben richtig gelöst. Bis zum nächsten Mal.")
        else:
            st_ = LERNSTAND.holen(L["wer"], L["fach"]) if (LERNSTAND and L["wer"]) else {}
            satz = unterricht.zusammenfassung(L["fach"], len(L["neu"]), L.get("wdh_fertig", 0), L["richtig"], st_)
        self.sprechen(satz, auftakt="stolz" if "stolz" in AUSDRUECKE else "freude", mensch=text, t_ende=t_ende, woertlich=True)

    # ------------------------------------------------------------------ Dolmetschen
    def uebersetzen(self, text, ziel):
        """Ein Satz in die Zielsprache. Großes Gehirn auf dem eigenen Server, sonst das lokale Modell. → Text oder ""."""
        n = [{"role": "system", "content": f"Du bist Dolmetscher. Übersetze, was der Mensch sagt, ins {SPRACH_NAME.get(ziel, ziel)}e: natürlich, so wie man es spricht. "
              "Antworte nur mit der Übersetzung, ohne Anführungszeichen, ohne Erklärung, ohne Umschrift."}, {"role": "user", "content": text}]
        fg = None if self.gast else fern_gehirn()
        try:
            if fg:
                with _fern_anfrage(fg, {"messages": n, "temperature": 0.2, "max_tokens": 300, "stream": False, "chat_template_kwargs": {"enable_thinking": False}}, 8) as r:
                    je = json.loads(r.read().decode())
                roh = je["choices"][0]["message"].get("content") or ""
                M("Übersetzen", str(fg.get("MODELL", "?")), f"Server {fg.get('NAME')}")
            else:
                with LOKAL: roh = chat(n, werkzeuge=False).get("content") or ""
                M("Übersetzen", _lokal_name(), "Jetson")
            return " ".join(re.sub(r"<think>.*?</think>", "", roh, flags=re.S).strip().strip("„“\"'").split())
        except Exception as e:
            print("  Übersetzen:", repr(e)[:120]); return ""

    def sag_in(self, text, sp):
        """Einen fertigen Text in einer Sprache sprechen (Dolmetschen): Englisch und Co. über das Stimm-Modell der Sprache,
        Vietnamesisch erkennt die Stimme am Text."""
        with self.denkt:
            E("zustand", "spricht"); E("antwort", text)
            if self.stimme and not self.nur_text():
                self.stimme.rede_sprache = sp if sp in SYSTEM_SPRACHE else "de"
                self.in_antwort, self.rede_ausdruck, self.rede_geste = True, "spricht", None
                try: self.stimme.sprich(in_saetze(text), self.spricht, self._auftakt)
                finally: self.in_antwort = False
            self.letzte = self.aktiv = self.letzte_mensch = time.monotonic()
            E("zustand", "hört zu")

    def dolmetschen(self, text, t_ende=None):
        """„Momo, übersetz für uns“ (Soll S-A3): ab da geht jeder Satz in die andere Sprache, bis „Momo, genug übersetzt“ oder
        fünf Minuten Stille. Deutsch ↔ die genannte Sprache; ohne Angabe die, in der zuletzt gesprochen wurde, sonst Englisch.
        → True, wenn der Satz damit erledigt ist."""
        d = self.dolmetsch
        if d and time.monotonic() - d["t"] > DOLMETSCH_AUS_S:
            print("  Dolmetschen: beendet (fünf Minuten kein Satz)"); E("info", "Dolmetschen beendet (Pause)")
            self.dolmetsch = d = None
            if hasattr(hoer, "AKTIV"): hoer.AKTIV = self.rede_sprache
        if d:
            if WECKWORT.search(hoer.norm(text)) and DOLMETSCH_ENDE.search(text) or re.fullmatch(r"\W*(genug|stopp?|das reicht|danke,? das reicht)\W*", text, re.I):
                self.dolmetsch = None; self.rede_sprache, self.sprache_fest = "de", False
                if hasattr(hoer, "AKTIV"): hoer.AKTIV = "de"
                print("  Dolmetschen: aus"); E("info", "Dolmetschen aus")
                self.sprechen("Okay, ich höre auf zu übersetzen.", mensch=text, t_ende=t_ende, woertlich=True); return True
            quelle = getattr(self, "sprache", "de")
            ziel = d["a"] if quelle == d["b"] else d["b"]
            ueb = self.uebersetzen(re.sub(r"^\W*(hey\s+)?momo\W+", "", text, flags=re.I), ziel)
            d["t"] = time.monotonic()
            if not ueb:
                self.sprechen("Das konnte ich gerade nicht übersetzen.", auftakt="verlegen", woertlich=True); return True
            print(f"  Dolmetschen {quelle if quelle == d['b'] else d['a']} → {ziel}: {ueb}"); E("info", f"Dolmetschen → {SPRACH_NAME.get(ziel, ziel)}")
            self.sag_in(ueb, ziel); return True
        if not DOLMETSCH_START.search(text): return False
        genannt = [c for c, woerter in SPRACH_WORT.items() if c != "de" and re.search(r"\b(%s)\w*" % woerter, text, re.I)]
        b = (genannt or [self.rede_sprache if self.rede_sprache != "de" else None])[0] or (self.fremd_vorher[0] if getattr(self, "fremd_vorher", None) else None) or "en"
        if b == "vi" and not self.kann_vi():
            self.sprechen(S_VI_FEHLT[0], auftakt="verlegen", mensch=text, t_ende=t_ende); return True
        if b not in SPRACH_NAME: b = "en"
        self.dolmetsch = {"a": "de", "b": b, "t": time.monotonic()}
        if hasattr(hoer, "AKTIV"): hoer.AKTIV = b
        if b == "vi" and getattr(self.stimme, "vi", None): self.stimme.vi.vorwaermen()
        print(f"  Dolmetschen: an, Deutsch ↔ {SPRACH_NAME[b]}"); E("info", f"Dolmetschen an: Deutsch ↔ {SPRACH_NAME[b]}")
        self.sprechen(f"Okay, ich übersetze zwischen Deutsch und {SPRACH_NAME[b]}. Sagt „Momo, genug übersetzt“, wenn ich aufhören soll.", mensch=text, t_ende=t_ende, woertlich=True)
        self.dolmetsch["t"] = time.monotonic()
        return True


    def person_bekannt(self, name):
        """Kennt Momo einen Menschen dieses Namens (Gesicht, Stimme, Gedächtnis, Profil)? → Name, wie er gespeichert ist, oder None."""
        n = " ".join((name or "").split()).lower()
        if not n or n == "?": return None
        alle = list(SEHEN.namen() if SEHEN is not None and hasattr(SEHEN, "namen") else []) + [x for x, _ in getattr(STIMMEN, "_BEKANNT", [])] + list(self.mem.personen())
        try: alle += list(PROFIL._lesen()) if PROFIL else []
        except Exception: pass
        return next((x for x in alle if x and x.lower() == n), None)

    def person_umbenennen(self, alt, neu):
        """Derselbe Mensch unter dem richtigen Namen: Gesicht, Stimme, Gedächtnis, Profil und der Rest. Nichts wird gelöscht; die
        Schreibweise (gehört → richtig) lernt Momo dazu. → Satz fürs Protokoll oder "" (nichts gefunden)."""
        teile = []
        def tu(was, f):
            try:
                n = f()
                if n: teile.append(was if n is True else f"{was} {n}")
            except Exception as e: print(f"  Umbenennen ({was}):", repr(e)[:80])
        if SEHEN is not None and hasattr(SEHEN, "umbenennen"): tu("Gesicht", lambda: SEHEN.umbenennen(alt, neu))
        if STIMMEN is not None and hasattr(STIMMEN, "umbenennen"): tu("Stimme", lambda: STIMMEN.umbenennen(alt, neu))
        tu("Gedächtnis", lambda: self.mem.wiki.umbenennen(alt, neu))
        for was, sp in (("Profil", PROFIL), ("Lernstand", LERNSTAND), ("Umgangston", UMGANG), ("Tagesroutine", ROUTINEN), ("Erlebnisse", BEZIEHUNG)):
            if sp is not None and hasattr(sp, "umbenennen"): tu(was, lambda sp=sp: sp.umbenennen(alt, neu))
        if not teile: return ""
        if schreibweise_lernen(alt, neu): teile.append("Schreibweise")
        r = f"Mensch umbenannt: {alt} → {neu} (" + ", ".join(teile) + ")"
        print("  " + r, flush=True); E("merken", r)
        return r

    def person_vergessen(self, name):
        """Alles über einen Menschen löschen: Gesicht, Stimme, Einträge im Gedächtnis. → (Satz fürs Protokoll, gab es etwas?)"""
        r = (SEHEN.vergessen(name) if SEHEN else "") + (STIMMEN.vergessen(name) if STIMMEN else "")
        nw = self.mem.wiki.vergessen(name)
        if nw: r += f" {nw} Wiki-Einträge gelöscht."
        try:
            if LERNSTAND and LERNSTAND.vergessen(name): r += " Lernstand gelöscht."
            if UMGANG and UMGANG.vergessen(name): r += " Umgangston gelöscht."
            if PROFIL and PROFIL.vergessen(name): r += " Personenprofil gelöscht."
            if ROUTINEN and ROUTINEN.vergessen(name): r += " Tagesroutine gelöscht."
            if BEZIEHUNG and BEZIEHUNG.vergessen(name): r += " Gemeinsame Erlebnisse gelöscht."
        except Exception as e: print("  Lernstand löschen:", repr(e)[:80])
        print("  ", r); E("merken", r); self.merken_frage = None
        return r, "gelöscht" in r

    def loesch_bitte(self, text, t_ende=None):
        """„Momo, vergiss mich / vergiss Tom / lösch alles über Paul“: fragt zurück, gelöscht wird erst auf ein Ja (dialog_antwort).
        → True, wenn der Satz so eine Bitte war."""
        v = PERSON_VERGISS.search(text)
        if not v or self.gast: return False
        roh = v.group(1)
        if roh.lower() in ("mich", "uns", "mein gesicht", "meine daten"):
            name = SEHEN.SICHT.get("person") if SEHEN else None
            if name in (None, "?"): name = self.kennt_wohl()
            if not name or name == "?":
                self.sprechen(S_VERGISS_WER[0], auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
        else:
            name = self.bekannter(roh) if roh[:1].isupper() else None
            if not name: return False                       # „vergiss das“, „lösch den Timer“, ein Name, den er nicht kennt: weiter wie bisher
        self.dialog = {"art": "vergessen_sicher", "name": name, "t": time.monotonic()}
        print(f"  Löschen auf Bitte: {name} – fragt zurück, ob das sicher ist"); E("merken", f"Löschen verlangt: {name} – Rückfrage")
        self.sprechen(S_VERGISS_SICHER[0].format(n=name), auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True)
        if self.dialog: self.dialog["t"] = time.monotonic()
        return True

    def ort_befehl(self, text, t_ende=None):
        """„Momo, du bist zuhause“ / „Momo, wir sind hier bei Oma“: das Netz, in dem er hängt, als Ort merken (ort.py). → True, wenn es so ein Satz war."""
        if ort is None or self.gast: return False
        zu, nm = ORT_ZUHAUSE.search(text), ORT_NAME.search(text)
        if not zu and not nm: return False
        if "?" in text: return False                         # „Bist du zuhause?“ ist eine Frage
        name = "zuhause" if zu else f"{nm.group(1).lower()} {nm.group(2).strip()}"
        r = ort.merken(name)
        if not r:
            self.sprechen(S_ORT_KEIN_NETZ[0], auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True); return True
        print("  " + r); E("merken", r)
        try: ort.pruefen(zuhause_laut_einstellung())
        except Exception: pass
        self.sprechen("Gut, das merke ich mir: Hier bin ich zuhause." if zu else f"Okay, wir sind {name}. Daran erkenne ich den Ort wieder.", auftakt="stolz", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def dynamik_setzen(self, text, ausdruck=None):
        """Lautstärke der nächsten Antwort einstellen (sprech_dynamik) und ins Protokoll schreiben, wenn sie nicht normal ist."""
        if self.stimme is None: return
        pm = getattr(self, "pegel_mensch", None)
        frisch = bool(pm and time.monotonic() - pm[2] < 20)
        f = sprech_dynamik(text, ausdruck, pm[0] if frisch else None, getattr(self, "pegel_mittel", None), nah=bool(frisch and pm[1]))
        self.stimme.dynamik = f
        if abs(f - DYN_NORMAL) > 0.01 and DYNAMIK:
            print(f"  (Lautstärke dieser Antwort: {'leise' if f <= DYN_LEISE + 0.01 else 'gedämpft' if f < DYN_NORMAL else 'laut' if f >= 0.95 else 'kräftig'}, Faktor {f:.2f}"
                  + (f"; Mensch sprach mit {pm[0]:.0f} dB{', nah' if pm[1] else ''}" if frisch else "") + ")")

    def ereignis_gehoert(self, art, w, hatte_text):
        """Husten, Niesen oder Lachen statt eines Satzes (ereignisse.py): nichts beantworten. Niesen → „Gesundheit!“ (höchstens alle
        20 s), Lachen → lachendes Gesicht, Husten → still. Der Whisper-Text kommt nicht ins Protokoll (Gäste-Modus)."""
        jetzt = time.monotonic()
        if not hasattr(self, "ereignis_t"): self.ereignis_t = {}
        self.ereignis_t[art] = jetzt
        print(f"  Ton: {EREIGNIS_NAME.get(art, art)} erkannt (Husten {w['husten']:.2f}, Niesen {w['niesen']:.2f}, Lachen {w['lachen']:.2f}, "
              f"Sprache {w['sprache']:.2f}, Grenze {EREIGNIS.GRENZE:.2f}){' – Whispers Text verworfen' if hatte_text else ''}, nicht beantwortet", flush=True)
        E("hoert", f"{EREIGNIS_NAME.get(art, art)} erkannt – nicht beantwortet")
        if art == "niesen" and not self.spricht.is_set() and jetzt - getattr(self, "gesundheit_t", -1e9) > 20.0:
            self.gesundheit_t = jetzt
            self.sprechen(wahl(S_GESUNDHEIT), auftakt="freude", woertlich=True, merken=False)
        elif art == "lachen":
            self.g.zeige("lachen" if "lachen" in AUSDRUECKE else "freude", immer=True)

    def veralbern(self, text, sicher=True):
        """Versucht jemand, Momo zu veralbern? → Antwortsatz oder None. Getipptes wird nur als Wahrheit vermerkt."""
        if self.gast or not sicher: return None
        bek = set(SEHEN.namen()) if SEHEN is not None and hasattr(SEHEN, "namen") else set()
        if STIMMEN: bek |= {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])}
        getippt = bool(getattr(self, "letzte_konsole", False))
        st_ = Momo.stimme_jetzt(self) if STIMMEN else None
        b_sicher = bool(st_ and st_ == BESITZER and stimme_deutlich())
        if not hasattr(self, "dritt_namen"): self.dritt_namen = []
        r = veralbern_pruefen(text, bek, self.dritt_namen, time.time(), getippt, b_sicher, BESITZER)
        if not r: return None
        art, w = r
        satz = wahl({"momo": S_VERALBERT_MOMO, "auftrag": S_VERALBERT_AUFTRAG, "dauer": S_VERALBERT_DAUER,
                     "widerspruch": S_VERALBERT_WIDERSPRUCH, "getippt": S_VERALBERT_GETIPPT}[art]).format(**w)
        print(f"  Veralbern erkannt ({art}): „{text[:80]}“ → Momo spielt nicht mit", flush=True)
        E("veralbert", f"{art}: {text[:80]}")
        return satz

    def namen_fluss(self, text, sicher=True):
        """Kennenlernen und Vergessen ohne Sprachmodell: Name aus dem Satz → Momo fragt um Erlaubnis → auf ein Ja
        speichert er Gesicht (und Stimme). Ohne Ja wird nichts gespeichert (Datenschutz).
        → (text, fest): fest ist der Satz, den Momo jetzt wörtlich sagt, oder None (dann antwortet Qwen3 auf text)."""
        if self.gast or not SEHEN: return text, None
        jetzt = time.time()
        g, person = SEHEN.SICHT.get("gesicht"), SEHEN.SICHT.get("person")
        nv_ = getattr(self, "namensvetter", None)
        if nv_ and jetzt - nv_[1] < 90:                  # Antwort auf „Wie ist dein Nachname, oder wie soll ich dich nennen?“
            self.namensvetter = None
            neu_ = namensvetter_name(nv_[0], text) if sicher and not (NEIN.search(text) and len(text.split()) <= 4) else None
            if not neu_:
                print(f"  Kennenlernen: Namensvetter {nv_[0]}, kein Zusatz verstanden → nichts gespeichert")
                return text, wahl(S_NAMENSVETTER_LASSEN)
            neu_ = " ".join(neu_.split())[:40]
            if neu_.lower() in {n.lower() for n in getattr(SEHEN, "namen", list)()}:
                print(f"  Kennenlernen: Namensvetter, auch {neu_} ist schon vergeben → nichts gespeichert")
                return text, wahl(S_NAMENSVETTER_BELEGT).format(n=neu_)
            self.merken_frage, self.merken_unklar, self.merken_offen_n = (neu_, jetzt), 0, 0
            print(f"  Kennenlernen: Namensvetter von {nv_[0]} heißt {neu_}, fragt um Erlaubnis")
            E("info", f"Name gehört: {neu_} (Namensvetter von {nv_[0]}) – fragt um Erlaubnis")
            return text, wahl(S_DARF).format(n=neu_)
        sieht_fremd = bool(g) and person in (None, "?")
        if self.merken_frage and jetzt - self.merken_frage[1] < 90:
            name = self.merken_frage[0]
            if NEIN.search(text):
                self.merken_frage = None
                print(f"  Kennenlernen: {name} sagt Nein, nichts gespeichert")
                return text, wahl(S_NICHT)

            vor_ihm_ = False
            try: vor_ihm_ = bool(SEHEN.schaut_her(min_groesse=NAH_GENUG) and SEHEN.schaut_an(5.0))
            except Exception: pass
            if JA.search(text) and not sicher and vor_ihm_:
                print(f"  Kennenlernen: „Ja“ für {name} undeutlich gehört, aber der Mensch steht vor Momo und sieht ihn an: gilt")
            if JA.search(text) and not sicher and not vor_ihm_:               # undeutlich und niemand vor ihm: nichts speichern, nochmal fragen
                # Höchstens zweimal nachfragen, dann lässt er es (Whisper erfindet bei Geräusch gern ein „Ja.“: ein unklares Ja
                # darf nie zum Speichern reichen). Der sichere Weg ist dann der Knopf „Ja, einverstanden“ in der Live-Ansicht.
                self.merken_unklar = getattr(self, "merken_unklar", 0) + 1
                if self.merken_unklar > 2:
                    self.merken_frage, self.merken_unklar = None, 0
                    print(f"  Kennenlernen: „Ja“ für {name} dreimal nur undeutlich gehört, nichts gespeichert")
                    return text, S_JA_UNKLAR[0].format(n=name)
                self.merken_frage = (name, jetzt)
                print(f"  Kennenlernen: „Ja“ für {name} nur undeutlich gehört, fragt noch einmal ({self.merken_unklar}/2)")
                return text, wahl(S_UNDEUTLICH_JA).format(n=name)
            if JA.search(text):
                r = SEHEN.kennenlernen(name)
                if r.startswith("Gesicht von") and STIMMEN: r += STIMMEN.kennenlernen(name)
                print("  Kennenlernen:", r); E("merken", r); messen("kennenlernen", ok=r.startswith("Gesicht von"))
                if r.startswith("Gesicht von"):
                    self.merken_frage = None
                    self.gemerkt = (name, jetzt, r); self.gegruesst[name] = jetzt
                    mo, self.merk_offen = getattr(self, "merk_offen", None), None
                    if mo and jetzt - mo[2] < 180 and mo[1].lower() == name.lower():      # „Merk dir …“ von eben: jetzt darf er
                        self.merk_ablegen(name, mo[0], "nach dem Kennenlernen")
                        return text, wahl(S_GEMERKT).format(n=name) + " Und das von eben habe ich mir gemerkt."
                    return text, wahl(S_GEMERKT).format(n=name)
                self.merken_frage = (name, jetzt)            # Frage bleibt offen: nochmal Ja genügt
                return text, wahl(S_MEHRERE if "mehrere" in r or "allein" in r else S_UNSCHARF)
            # gespeichert): bei der Frage bleiben und sie höchstens zweimal wiederholen, dann freundlich lassen.
            if not vorstellung(text) and not WER_BIN_ICH.search(text) and len(text.split()) <= 8:
                self.merken_offen_n = getattr(self, "merken_offen_n", 0) + 1
                if self.merken_offen_n > 2:
                    self.merken_frage, self.merken_offen_n = None, 0
                    print(f"  Kennenlernen: von {name} kam zweimal weder Ja noch Nein, nichts gespeichert")
                    return text, S_DARF_LASSEN[0].format(n=name)
                self.merken_frage = (name, jetzt)
                print(f"  Kennenlernen: weder Ja noch Nein von {name} („{text[:40]}“), fragt noch einmal ({self.merken_offen_n}/2)")
                return text, S_DARF_NOCHMAL[0].format(n=name)
        if WER_BIN_ICH.search(text) and len(text.split()) <= 8:
            kennt = person if (g and person not in (None, "?")) else (self.stimme_person[0] if self.stimme_person[0] and jetzt - self.stimme_person[2] < 8 else None)
            if kennt: return text, f"Du bist {kennt}."
            self.name_gefragt_t = jetzt
            print("  Kennenlernen: „Wie heiße ich?“ von jemandem, den Momo nicht kennt: fragt nach dem Namen")
            return text, S_KENN_NICHT[0]
        if not sieht_fremd:
            # Stellt sich jemand vor, den Momo gerade nicht sieht (und nicht an der Stimme kennt): sagen, was fehlt, und
            nv = vorstellung(text) if sicher and not g and not self.kennt_wohl() else None
            if not nv and sicher and not g and jetzt - getattr(self, "name_gefragt_t", 0) < 60: nv = nur_name(text)
            bek_ = self.bekannter(nv) if nv and hasattr(self, "bekannter") else None
            if nv and bek_ and bek_.lower() == nv.lower():            # Momo kennt den Namen: Stimme nur nicht erkannt
                self.gespraechspartner, self.name_gefragt_t = bek_, 0
                self.stimme_person = [bek_, 0.0, time.time()]           # für dieses Gespräch gilt er als erkannt (nicht gespeichert)
                print(f"  Kennenlernen: ohne Gesicht nennt sich die Stimme {bek_} (bekannt): gilt für dieses Gespräch"); E("info", f"Stimme ohne Gesicht: {bek_}")
                return text, wahl(S_STIMME_ERKANNT).format(n=bek_)
            if nv:
                self.vorgestellt = (nv[:1].upper() + nv[1:], jetzt)
                print(f"  Kennenlernen: Name gehört ({self.vorgestellt[0]}), sieht die Person aber nicht: bittet sie vor die Kamera")
                E("info", f"Name gehört: {self.vorgestellt[0]} – sieht die Person aber nicht")
                return text, wahl(S_ZEIG_DICH).format(n=self.vorgestellt[0])
            anders = vorstellung(text, gruss_noetig=True) if sicher and g and person not in (None, "?") else None
            if anders and anders.lower() != str(person).lower() and anders.lower() not in {n.lower() for n in SEHEN.namen()}:
                anders = anders[:1].upper() + anders[1:]
                self.merken_frage, self.merken_unklar = (anders, jetzt), 0
                print(f"  Kennenlernen: Gesicht galt als {person}, die Person stellt sich als {anders} vor: fragt um Erlaubnis")
                E("info", f"Name gehört: {anders} (Gesicht galt als {person}) – fragt um Erlaubnis")
                return text, wahl(S_DARF).format(n=anders)
            if anders and anders.lower() != str(person).lower() and not mehrere_im_raum():
                st_ = Momo.stimme_jetzt(self) if STIMMEN else None
                if st_ and str(st_).lower() == anders.lower() and stimme_deutlich():
                    print(f"  Kennenlernen: Gesicht galt als {person}, Stimme deutlich {st_} → Momo glaubt der Stimme (nichts gespeichert)", flush=True)
                    E("info", f"verwechselt: Gesicht {person}, Stimme {st_}")
                    return text, wahl(S_VERWECHSELT).format(n=st_)
                print(f"  Veralbern erkannt (ich): {person} im Bild nennt sich {anders} (auch ein Bekannter) → Momo fragt nach", flush=True)
                E("veralbert", f"ich: {person} nennt sich {anders}")
                return text, wahl(S_VERALBERT_ICH).format(p=person, n=anders[:1].upper() + anders[1:])
            if vorstellung(text): print(f"  Kennenlernen: Vorstellung gehört, aber nichts zu tun (Gesicht: {'keins' if not g else person}, sicher verstanden: {sicher})")
            return text, None
        frage_kam = any(FRAGT_NAME.search(m["content"]) for m in self.verlauf[-2:] if m["role"] == "assistant" and isinstance(m.get("content"), str)) \
            or jetzt - getattr(self, "name_gefragt_t", 0) < 60      # er hat eben nach dem Namen gefragt (auch in eigenen Worten)
        name = vorstellung(text, gruss_noetig=False) or (NAME_ICHBIN.search(text).group(1) if frage_kam and NAME_ICHBIN.search(text) else None)
        vg = getattr(self, "vorgestellt", None)
        if not name and vg and jetzt - vg[1] < 120:        # eben vorgestellt, jetzt steht die Person vor ihm
            name = vg[0]
        self.vorgestellt = None
        if not name and frage_kam:                       # nur der Name als Antwort: „Tom.“
            w = re.findall(r"[A-Za-zÄÖÜäöüß-]+", text)
            if 1 <= len(w) <= 2 and w[0][:1].isupper() and not (JA.search(text) or NEIN.search(text)): name = w[0]
        if not name or name.lower() in KEIN_NAME:
            if frage_kam: print(f"  Kennenlernen: nach dem Namen gefragt, aber keinen Namen im Satz gefunden: „{text[:60]}“")
            return text, None
        if not sicher:                                   # Whisper war unsicher: keinen geratenen Namen übernehmen
            print(f"  Kennenlernen: Name ({name}) nur undeutlich gehört" + (", fragt noch einmal" if frage_kam else ", übernimmt ihn nicht"))
            return text, (wahl(S_UNDEUTLICH_NAME) if frage_kam else None)
        name = name[:1].upper() + name[1:]
        if name.lower() in {n.lower() for n in getattr(SEHEN, "namen", list)()}:
            # Ein Fremder sagt „Ich bin Tom“: ein Ja hätte das fremde Gesicht unter Tom gespeichert. Es gibt aber andere Toms
            # – Momo fragt nach einem Zusatz und speichert unter dem vollen Namen.
            self.namensvetter = (name, jetzt)
            print(f"  Kennenlernen: Gesicht unbekannt, nennt sich {name} (Name schon vergeben) → fragt nach Nachname oder Rufnamen", flush=True)
            E("info", f"Namensvetter: {name} – fragt nach einem Zusatz")
            return text, wahl(S_NAMENSVETTER).format(n=name)
        self.merken_frage, self.merken_unklar, self.merken_offen_n = (name, jetzt), 0, 0
        print(f"  Kennenlernen: Name gehört ({name}), fragt um Erlaubnis")
        E("info", f"Name gehört: {name} – fragt um Erlaubnis")
        return text, wahl(S_DARF).format(n=name)

    def eigene_worte(self, text, mensch=None, frei=None):
        """Fester Satz → Momos eigene Worte, wenn das große Gehirn auf eigenem Server da ist (, „auch
        seine festen Sätze sind Quatsch, er muss individuell agieren“). Gleicher Inhalt, passend zur Lage und zum Gespräch.
        Kommt in EIGEN_WORTE_S nichts Brauchbares, bleibt der feste Satz. Die Frage nach der Einwilligung bleibt wörtlich."""
        if not EIGENE_WORTE or mensch or WOERTLICH.search(text) or self.gast: return text, None
        q = fern_gehirn()
        if not q: return text, None
        try:
            lage = self.lage()
            verlauf = [m for m in self.verlauf[-6:] if isinstance(m.get("content"), str)]
            n = [{"role": "system", "content": "Du bist Momo, ein kleiner Roboter. Alles, was du schreibst, wird laut gesprochen.\n" + SEELE_TEXT}] + verlauf + \
                [{"role": "user", "content": f"[{lage}]\n" + (f"Der Mensch hat gerade gesagt: „{mensch}“\n" if mensch else "") +
                  (frei if frei else
                   "[Aufgabe, nicht vorlesen: Du willst jetzt den folgenden Satz zum Menschen sagen. Formuliere ihn um, in deinen eigenen "
                   "Worten, so wie du gerade drauf bist und passend zur Lage. Er bleibt an den Menschen gerichtet. Ist er eine Frage "
                   "an den Menschen, bleibt er dieselbe Frage: Du beantwortest sie NICHT selbst. Ist er keine Frage, stellst du auch keine "
                   "(keine angehängte Frage wie „Lust?“ oder „Oder?“). Gleicher Inhalt, nichts dazuerfinden: keine Erlebnisse, nichts, was du "
                   "gerade getan hättest, nichts über Laufen oder Beine, wenn es nicht in der Lage steht. "
                   f"höchstens zwei kurze Sätze, auf Deutsch, ohne Klammern und ohne Gefühls-Marke.]\nSatz: {text}")}]
            n = prompt_einpassen(n, FERN.get("kontext"))[0]
            with _fern_anfrage(q, {"messages": n, "temperature": 0.6, "top_p": 0.9, "max_tokens": 300, "stream": False,
                                   "chat_template_kwargs": {"enable_thinking": False}}, EIGEN_WORTE_S) as r:
                je = json.loads(r.read().decode())
            neu = je["choices"][0]["message"].get("content") or ""
            ue = je.get("usage") or {}
            ST(q.get("MODELL"), f"Server {q.get('NAME')}", ue.get("prompt_tokens"), ue.get("completion_tokens"), n, neu)
            neu = sauber(re.sub(r"<think>.*?</think>", "", neu, flags=re.S)).strip().strip("„“\"")
            # am Gerät: „Hey Tom, schön dass“ – die Umformulierung brach ab und wurde so gesprochen. Abgeschnitten
            # (Ende „length“ oder kein Satzzeichen am Schluss, obwohl die Vorlage eines hat): der feste Satz bleibt.
            if je["choices"][0].get("finish_reason") == "length" or (text.rstrip()[-1:] in ".!?" and neu[-1:] not in ".!?…"):
                if je["choices"][0].get("finish_reason") == "length": kontext_lernen({"schluss": "length", "ein": ue.get("prompt_tokens"), "aus": ue.get("completion_tokens")}, 300)
                print(f"  (eigene Worte: Antwort abgeschnitten – „{neu[-40:]}“ –, fester Satz bleibt)"); return text, None
            # aus der Frage „Welche Musik hörst du gern?“ wurde eine Aussage über sich selbst. Frage bleibt Frage.
            if 2 <= len(neu) <= 220 and not re.search(r"[\[\]{}]", neu) and not (mensch and ist_echo(neu, mensch)) \
                    and (frei or ("?" in neu) == ("?" in text)):
                if lauf_prahlerei(neu) and not laufen_frei():
                    print(f"  (eigene Worte: falsche Aussage übers Laufen – „{neu}“ –, fester Satz bleibt)"); return text, None
                return zahlen_ausschreiben(neu), q.get("NAME")
        except Exception as e:
            print(f"  (eigene Worte: großes Gehirn zu langsam oder nicht da – fester Satz; {repr(e)[:80]})")
        return text, None

    def nur_text(self):
        return bool(self.stumm_modus)

    def stumm_setzen(self, an, woher=""):
        """Stumm-Modus („Schalter silent mode on off. Silent off, dann antwortet er über Lautsprecher,
        silent on nur über Terminal im Dashboard. Dient auch zum Testen.“): an = Momo hört, denkt und antwortet wie immer,
        aber nur als Text auf den Seiten; aus dem Lautsprecher kommt nichts. Gilt bis zum Ausschalten oder Neustart."""
        an = bool(an)
        if an == self.stumm_modus: return
        self.stumm_modus = an
        if self.stimme is not None: self.stimme.stumm = an
        if BLICK: BLICK.STUMM[0] = an
        if an and self.musik_an(): self.musik.stopp(); self._musik_ton(False)
        txt = ("Stumm-Modus an: Momo antwortet nur als Text im Dashboard, kein Ton" if an else "Stumm-Modus aus: Momo spricht wieder über den Lautsprecher") + (f" ({woher})" if woher else "")
        print("  " + txt); E("info", txt)

    def laut_befehl(self, text, t_ende=None):
        """„Sprich leise / lauter / laut“: Lautstärke der Stimme in drei Stufen, fest im Programm (
        „spreche laut“ nur „Ich spreche schon laut“ und änderte nichts). → True, wenn der Satz so ein Befehl war."""
        if STUMM_BITTE.search(text):                           # „Stumm-Modus an“, „antworte nur als Text“ / „Stumm-Modus aus“
            if re.search(r"\b(aus|off|beenden|ende)\b", text, re.I):
                self.stumm_setzen(False, "auf Zuruf"); self.sprechen("Okay, du hörst mich wieder.", mensch=text, t_ende=t_ende)
            else:
                self.stumm_setzen(True, "auf Zuruf"); self.sprechen("Okay, ich antworte nur noch als Text. Sag oder schreib „sprich laut“, dann hörst du mich wieder.", mensch=text, t_ende=t_ende)
            return True
        w = laut_wunsch(text, self.musik_an())
        if not w or self.stimme is None: return False
        if self.stumm_modus and w in ("laut", "lauter", "normal"):   # „Sprich laut“ beendet den Stumm-Modus
            self.stumm_setzen(False, "„sprich laut“"); self.stimme.volumen = 1.0
            self.sprechen("Okay, ich spreche wieder laut.", mensch=text, t_ende=t_ende); return True
        if getattr(self.stimme, "ton_fehler", None):            # ehrlich: lauter hilft nicht, wenn gar nichts herauskommt
            self.sprechen(S_TON_FEHLT[0], auftakt="verlegen", mensch=text, t_ende=t_ende); return True
        alt = getattr(self.stimme, "volumen", 1.0)
        i = min(range(len(LAUT_STUFEN)), key=lambda k: abs(LAUT_STUFEN[k][1] - alt))
        if w in ("laut", "normal"): i_neu = len(LAUT_STUFEN) - 1
        elif w == "leise": i_neu = 0
        else: i_neu = max(0, min(len(LAUT_STUFEN) - 1, i + (1 if w == "lauter" else -1)))
        name, v = LAUT_STUFEN[i_neu]
        self.stimme.volumen = v
        print(f"  Lautstärke der Stimme: {name} ({int(v * 100)} %)"); E("info", f"Lautstärke der Stimme: {name}")
        if i_neu == i and w == "lauter": satz = "Lauter kann ich nicht. Das ist schon meine volle Lautstärke."
        elif i_neu == i and w == "leiser": satz = "Leiser kann ich nicht, sonst hörst du mich nicht mehr."
        else: satz = f"Okay, ich spreche jetzt {name}."
        self.sprechen(satz, mensch=text, t_ende=t_ende); return True

    def kontakt_zaehlen(self, mensch):
        """Ein Wortwechsel mit einem Menschen, den Momo kennt: für die Vertrautheit zählen (beziehung.py). Nie im Gäste- oder Vorführ-Modus."""
        if not (mensch and BEZIEHUNG and VERTRAUT_AN) or getattr(self, "gast", True): return
        try:
            wer = Momo.lern_person(self)
            if wer: BEZIEHUNG.kontakt(wer)
        except Exception: pass

    def erlebnis(self, text, wer=None):
        """Etwas Gemeinsames festhalten (Halbsatz wie „haben wir Spanisch geübt“). → True, wenn neu."""
        if not (text and BEZIEHUNG and VERTRAUT_AN) or getattr(self, "gast", True): return False
        try:
            wer = wer or Momo.lern_person(self)
            if wer and BEZIEHUNG.erlebnis(wer, text):
                print(f"  Gemeinsam erlebt ({wer}): {text}"); return True
        except Exception as e: print("  Erlebnis:", repr(e)[:100])
        return False

    def gemeinsames(self, name):
        """Bei der Begrüßung, höchstens einmal am Tag: ein Satz über etwas, das Momo und dieser Mensch zusammen erlebt haben. → True, wenn gesagt."""
        if not (BEZIEHUNG and VERTRAUT_AN) or self.gast or not name or name == "?": return False
        satz = BEZIEHUNG.erinnerung(name)
        if not satz: return False
        print(f"  Vertrautheit: erinnert {name} an etwas Gemeinsames"); E("info", f"erinnert {name} an etwas Gemeinsames")
        self.sprechen(satz, auftakt="freude", woertlich=True)
        return True

    def sprechen(self, text, auftakt=None, geste=None, mensch=None, merken=True, t_ende=None, woertlich=False, frei=None):
        """Fester Satz: sofort und zuverlässig. Mit großem Gehirn sagt Momo ihn in eigenen Worten (eigene_worte).
        mensch: der Satz des Menschen davor (für den Verlauf)."""
        self.selbst_letzte = None                      # Selbstprüfung: ein „Nein“ nach einem festen Satz gilt nicht der Antwort davor
        if getattr(self, "geht_aus", False) and text not in S_AUS_ECHT: return
        self.kontakt_zaehlen(mensch)
        with self.denkt:
            if self.stimme is not None: self.stimme.rede_sprache = "de"      # feste Sätze sind deutsch
            self.aktiv, self.t_ton = time.monotonic(), None
            aus = auftakt or gefuehl(text)
            self.dynamik_setzen(text, aus)
            fest = text
            if fest in S_WER or fest in S_WER_HAND or fest in S_UEBRIGENS or fest in S_UNDEUTLICH_NAME: self.name_gefragt_t = time.time()
            text, von = (text, None) if woertlich else self.eigene_worte(text, mensch, frei) if frei else self.eigene_worte(text, mensch)
            self.letzter_satz = text
            if von: M("Denken (eigene Worte statt fester Sätze)", str((wissen.eigenes() or {}).get("MODELL", "?")), f"Server {von}")
            self.rede_ausdruck, self.rede_geste, self.in_antwort = (None if aus == "spricht" else aus), geste, True
            self.rede_gestik = None                    # vorgemerkte Geste des Gehirns gilt nur für diese Antwort
            self.rede_kopf = kopf_geste(text)
            print(f"  Momo ({'eigene Worte über ' + von + ', Vorlage: ' + fest if von else 'fester Satz'}): {text}"); E("zustand", "spricht"); E("antwort", text)
            self.frage_zuletzt = fest.rstrip().endswith("?") or (bool(mensch) and text.rstrip().endswith("?"))
            try:
                if self.stimme and not self.nur_text(): self.stimme.sprich_fest(in_saetze(text), self.spricht, self._auftakt)
                else: self.g.zeige(aus if aus != "spricht" else "freude", immer=True)
            finally:
                self.in_antwort = False
            if merken:
                neu = ([{"role": "user", "content": mensch}] if mensch else []) + [{"role": "assistant", "content": text}]
                self.verlauf = (self.verlauf + neu)[-verlauf_max():]
            self.letzte = self.aktiv = time.monotonic()
            if mensch: self.letzte_mensch = self.letzte
            m = dict(self.stimme.zuletzt if self.stimme else {})
            if t_ende and self.t_ton: m["antwortbeginn_s"] = round(self.t_ton - t_ende, 2)
            messen("fester_satz", **m)
            E("zustand", "hört zu")

    def ruhe_abwarten(self):
        """Vor jedem Satz (stimme._abspielen): Spricht gerade jemand, wartet Momo, bis RUHE_PAUSE s Ruhe ist, höchstens RUHE_MAX s – und schaut dabei
        zuhörend. Nicht bei laufendem Fernseher oder Musik (dort ist immer „Sprache“). ."""
        if not RUHE_WARTEN or not hasattr(hoer, "spricht_jemand") or self.musik_an() or time.monotonic() < getattr(self, "medien_bis", 0.0): return
        if not hoer.spricht_jemand(RUHE_PAUSE): return
        t0 = time.monotonic()
        try: self.g.zeige("zuhoeren" if "zuhoeren" in AUSDRUECKE else "neugierig", immer=True)
        except Exception: pass
        while hoer.spricht_jemand(RUHE_PAUSE) and time.monotonic() - t0 < RUHE_MAX: time.sleep(0.05)
        dt = time.monotonic() - t0
        print(f"  (Momo wartet, bis Ruhe ist: {dt:.1f} s" + (", Höchstzeit erreicht" if dt >= RUHE_MAX else "") + ")", flush=True)
        E("zustand", f"wartet {dt:.1f} s, bis Ruhe ist")

    def gast_still(self):
        """Keine Floskel: „Sei still“, Schlaf, Telefonat, Unterricht (dort spricht Momo vor, eine Floskel stört)."""
        return time.monotonic() < self.ruhe_bis or telefon_an(self) or bool(getattr(self, "lektion", None))

    def floskel_planen(self, text):
        """Kommt FLOSKEL_NACH s nach diesem Satz noch kein Ton von Momo, sagt er kurz eine Floskel; die Antwort folgt danach."""
        t0 = time.monotonic(); self.floskel_t0 = t0
        def warten():
            time.sleep(FLOSKEL_NACH)
            if getattr(self, "floskel_t0", None) != t0 or self.aktiv >= t0 or self.letzte >= t0 or self.spricht.is_set(): return
            if getattr(self, "satz_t", 0.0) >= t0: return            # die Antwort ist schon da, die Stimme rechnet sie gerade
            if not getattr(self, "in_hoere", 0): return              # schon fertig (nichts zu sagen)
            f_ = floskel_waehlen(text, getattr(self, "floskel_zuletzt", None)); self.floskel_zuletzt = f_
            print(f"  Floskel nach {FLOSKEL_NACH:.1f} s ohne Antwort: „{f_}“", flush=True)
            try: self.stimme.sag(f_, self.spricht)
            except Exception as e: print("  Floskel:", repr(e)[:80])
        threading.Thread(target=warten, daemon=True).start()

    def ausschalten(self, text, t_ende=None, bestaetigt=False):
        """Ausschalten in zwei Schritten. Schritt 1: Momo fragt zurück, auch ohne „Momo“ im Satz
       . Schritt 2 (bestaetigt: Ja auf die Rückfrage): still ohne Zeitgrenze (zur_ruhe)."""
        if bestaetigt: Momo.zur_ruhe(self, text, t_ende, True); return
        self.dialog = {"art": "aus_sicher", "t": time.monotonic()}
        print("  Ausschalten: Befehl verstanden – fragt zurück, ob er sich wirklich ausschalten soll"); E("info", "Ausschalten: Rückfrage")
        self.sprechen(wahl(S_AUS_FRAGE), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)

    def fortsetzen(self, t_ab):
        """FORTSETZEN_S nach einem Zwischenruf: Hat seitdem niemand gesprochen, war es ein Fehlalarm. Dann den unterbrochenen Satz und den
        Rest der Antwort sagen (nicht neu ins Gespräch: dort steht die Antwort schon). → True, wenn er weiterredet."""
        st = self.stimme
        if st is None or t_ab is None or getattr(st, "abbruch_t", None) != t_ab or not getattr(st, "abgebrochen", False): return False
        jetzt = time.monotonic()
        mensch = HOER.get("satz_start", 0.0) > t_ab or (hasattr(hoer, "spricht_jemand") and hoer.spricht_jemand(1.0)) \
            or self.letzte_mensch > t_ab
        if mensch or jetzt - t_ab > FORTSETZEN_MAX_S or self.spricht.is_set() or self.denkt.locked() or self.nur_text(): return False
        rest = st.rest_nach_abbruch() if hasattr(st, "rest_nach_abbruch") else []
        if not rest: return False
        print(f"  Zwischenruf ohne Satz danach (Fehlalarm?): Momo redet weiter ({len(rest)} Satz/Sätze)", flush=True)
        E("info", "Zwischenruf ohne Satz: Momo redet weiter")
        with self.denkt:
            self.rede_ausdruck, self.rede_geste, self.in_antwort = None, None, True
            self.rede_gestik = None                    # vorgemerkte Geste des Gehirns gilt nur für diese Antwort
            try: st.sprich(rest, self.spricht, self._auftakt)           # nicht sprich_fest: Antworten nicht in den Satz-Speicher
            finally: self.in_antwort = False
        return True

    def aus_haltung(self):
        """Vor dem Beenden: Augen aus, Antennen ganz unten (ANT_AUS), Eigenleben der Firmware aus – so bleibt es ohne Programm."""
        try: self.k.roh("schlafend", 300, immer=True)
        except Exception as e: print("  Gesicht:", repr(e)[:80])
        if self.ant:
            try: self.ant.haltung(*ANT_AUS, dauer=1.2, vorrang=True)
            except Exception as e: print("  Antennen:", repr(e)[:80])
        try:                                           # laufende Geste beenden, Arme langsam in die Grundstellung (Drehmoment bleibt)
            import gestik_anschluss
            gestik_anschluss.aus(self.k)
        except Exception as e: print("  Gesten:", repr(e)[:80])
        if getattr(self, "hals", None):                # Kopf gerade, Drehmoment bleibt (der Hals hält ihn sonst nicht)
            try: self.hals.aus()
            except Exception as e: print("  Hals:", repr(e)[:80])
        try:
            self.senden({"t": "idle", "on": False})
            self.senden({"t": "bright", "pct": 0})
        except Exception as e: print("  Gesicht: Licht nicht aus:", repr(e)[:80])
        print("  Ausschalten: Augen aus, Antennen unten, Kopf gerade", flush=True)

    def zur_ruhe(self, text, t_ende=None, aus_=False):
        """Ausgeschaltet (aus_, nach Bestätigung) oder Schlafen auf Zuruf („Gute Nacht“): Musik aus, ein Satz, nach dem Ausreden Augen zu.
        Ausgeschaltet mit eingerichtetem Einschalt-Dienst: danach Programm beenden (ECHT_AUS)."""
        if getattr(self, "geht_aus", False): return
        if self.musik_an(): self.musik.stopp()
        echt_ = aus_ and echt_aus_bereit()
        self.geht_aus = echt_
        self.ruhe_bis = float("inf") if aus_ else time.monotonic() + SCHLAF_DAUER
        print("  Ausgeschaltet nach Bestätigung: Programm wird nach dem Satz beendet, einschalten über das Dashboard" if echt_
              else "  Ausgeschaltet nach Bestätigung: still ohne Zeitgrenze, nur „Momo“ schaltet ihn wieder an (Einschalt-Dienst nicht eingerichtet)" if aus_
              else "  Schlafen auf Zuruf: nur „Momo“ weckt ihn")
        if aus_: E("zustand", "aus")
        self.sprechen(wahl(S_AUS_ECHT) if echt_ else wahl(S_AUS) if aus_ else S_SCHLAF[0], mensch=text, t_ende=t_ende, woertlich=aus_)
        def hinlegen():
            for _ in range(100):                            # erst ausreden, dann Augen zu
                if not self.spricht.is_set() and not self.denkt.locked(): break
                time.sleep(0.2)
            self.tiefschlaf = True; self.einschlafen()
            if echt_:
                Momo.aus_haltung(self)
                if not self.gast:                           # das letzte Gespräch noch auswerten (sonst nur nach LERN_PAUSE s Stille)
                    l_ = threading.Thread(target=self.lernen, args=("Ausschalten",), daemon=True); l_.start(); l_.join(AUS_LERNEN_S)
                time.sleep(1.5)                             # Antennen unten, Licht aus, bevor das Programm endet
                programm_beenden("sprachbefehl")
                time.sleep(20.0)                            # läuft das Programm dann noch, hat systemctl nicht gewirkt: wieder ansprechbar
                self.geht_aus = False; print("  Ausschalten: Programm läuft noch, Momo hört wieder zu", flush=True)
        threading.Thread(target=hinlegen, daemon=True).start()

    def hoere(self, text, t_ende=None, sicher=True, fueller=False, bestaetigt=False):
        """Einen gehörten oder getippten Satz verarbeiten (Hülle: merkt sich, dass gerade verarbeitet wird, für floskel_planen)."""
        if getattr(self, "geht_aus", False): print("  (schaltet sich gerade aus: Satz nicht mehr bearbeitet)"); return
        text = aus_deuten(text)
        self.in_hoere = getattr(self, "in_hoere", 0) + 1          # Zähler: hoere() ruft sich manchmal selbst auf („Ja.“ nach Rückfrage)
        try: return Momo._hoere(self, text, t_ende, sicher, fueller, bestaetigt)
        finally: self.in_hoere -= 1

    def _hoere(self, text, t_ende=None, sicher=True, fueller=False, bestaetigt=False):
        """Ein Satz vom Menschen (Mikrofon oder Konsole): fester Ablauf (Kennenlernen) oder freie Antwort von Qwen3.
        sicher=False: Whisper war sich nicht sicher – dann werden daraus keine Namen und keine Zustimmung gelesen."""
        self.letzte_konsole = t_ende is None and sicher          # getippt in der Live-Ansicht (angemeldet): gilt mehr als Gehörtes
        if time.monotonic() - getattr(self, "geste_t", -99.0) < 4.0 and len(text.split()) <= 2 and (JA.search(text) or NEIN.search(text)) and self.frage_offen() is None:
            print("  (das gesprochene Ja oder Nein kam zur Geste dazu: schon beantwortet)"); return
        try: self.geste_werte(text)                          # Kopfbewegung zu einem gesprochenen Ja/Nein mitschreiben (Schwellen einstellen)
        except Exception: pass
        # Nur getippt (t_ende fehlt): gesprochen träfe „Fahrrad schreibt man zusammen“, und Whisper kann das richtige Wort ohnehin nicht schreiben.
        getippt_ = t_ende is None and sicher and not getattr(self, "gast", False)
        if getippt_ and TV_VERGESSEN.search(text):
            n_ = self.mem.wiki.quelle_zaehlen("Fernsehen") if hasattr(self.mem.wiki, "quelle_zaehlen") else 0
            if not n_:
                self.sprechen("Aus dem Fernsehen habe ich mir nichts gemerkt.", mensch=text, t_ende=t_ende, woertlich=True); return
            self.dialog = {"art": "tv_vergessen", "n": n_, "t": time.monotonic()}
            self.sprechen(f"Ich habe mir {zahlen_ausschreiben(str(n_))} Dinge aus dem Fernsehen gemerkt. Soll ich sie alle vergessen? Sag Ja oder Nein.",
                          mensch=text, t_ende=t_ende, woertlich=True); return
        if getippt_ and SCHREIB_LISTE.search(text):
            self.sprechen(schreibweisen_satz(), mensch=text, t_ende=t_ende, woertlich=True); return
        mw_ = SCHREIB_WEG.search(text) if getippt_ else None
        if mw_:
            n_ = schreibweise_vergessen(mw_.group("w"))
            if n_: print(f"  Schreibweise zurückgenommen: „{mw_.group('w')}“ ({n_} Einträge)"); E("merken", f"Schreibweise zurückgenommen: {mw_.group('w')}")
            self.sprechen(f"Okay, die Schreibweise {mw_.group('w')} ist weg." if n_ else f"Eine Schreibweise {mw_.group('w')} habe ich nicht.", mensch=text, t_ende=t_ende, woertlich=True); return
        if getippt_:
            import stimme as st_
            if AUSSPRACHE_LISTE.search(text):
                d_ = st_.aussprachen()
                self.sprechen("Diese Aussprachen kenne ich: " + "; ".join(sorted(d_)) + "." if d_ else "Ich habe noch keine Aussprache gelernt.", mensch=text, t_ende=t_ende, woertlich=True); return
            ma_ = AUSSPRACHE_WEG.search(text)
            if ma_:
                n_ = st_.aussprache_vergessen(ma_.group("w"))
                if n_: print(f"  Aussprache zurückgenommen: „{ma_.group('w')}“"); E("merken", f"Aussprache zurückgenommen: {ma_.group('w')}")
                self.sprechen(f"Okay, {ma_.group('w')} spreche ich wieder so, wie es da steht." if n_ else f"Eine Aussprache für {ma_.group('w')} habe ich nicht.", mensch=text, t_ende=t_ende, woertlich=True); return
            ma_ = AUSSPRACHE_LERNEN.search(text)
            if ma_:
                a_, b_ = ma_.group("a") or ma_.group("a2"), ma_.group("b") or ma_.group("b2")
                if st_.aussprache_lernen(a_, b_):
                    print(f"  Aussprache gelernt: „{a_}“ spricht Momo „{b_}“ (geschrieben bleibt {a_})"); E("merken", f"Aussprache: {a_} → {b_}")
                    self.sprechen(f"Okay. So spreche ich es ab jetzt: {a_}.", mensch=text, t_ende=t_ende, woertlich=True); return
            mp_ = PERSON_UMBENENNEN.search(text) or SCHREIBWEISE.search(text)
            if mp_:
                gd_ = mp_.groupdict()
                a_, b_ = gd_.get("a") or gd_.get("a2"), gd_.get("b") or gd_.get("b2")
                alt_ = self.person_bekannt(a_)
                if alt_ and b_ and alt_.lower() != b_.lower():
                    neu_n = " ".join(b_.split()).title()[:40]
                    if self.person_bekannt(neu_n):
                        self.sprechen(f"{neu_n} kenne ich schon als jemand anderen. Zusammenlegen mache ich nicht von selbst.", mensch=text, t_ende=t_ende, woertlich=True); return
                    self.dialog = {"art": "person_umbenennen", "alt": alt_, "name": neu_n, "t": time.monotonic()}
                    print(f"  Mensch umbenennen: „{alt_}“ → „{neu_n}“ – Rückfrage", flush=True)
                    self.sprechen(S_PERSON_UMBENENNEN_FRAGE[0].format(alt=alt_, n=neu_n), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return
        neu_ = []
        for ms_ in (SCHREIBWEISE.finditer(text) if getippt_ else ()):
            a_, b_ = ms_.group("a") or ms_.group("a2"), ms_.group("b") or ms_.group("b2")
            if schreibweise_lernen(a_, b_):
                print(f"  Schreibweise gelernt: „{a_}“ → „{b_}“ (gilt ab jetzt für alles Gehörte)"); E("merken", f"Schreibweise: {a_} → {b_}"); neu_.append((a_, b_))
        if neu_:
            ziel_, alt_ = ", ".join(dict.fromkeys(b for _, b in neu_)), " oder ".join(a for a, _ in neu_)
            self.sprechen(f"Okay, {ziel_} schreibe ich ab jetzt richtig. Das gilt für alles, was ich höre, auch wenn jemand anderes {alt_} heißt.", mensch=text, t_ende=t_ende, woertlich=True); return
        text = schreibweisen_anwenden(text)
        text = GENIESST.sub(lambda m: f"{m.group(1)}{m.group(2)} geniest", text)
        v_ = self.veralbern(text, sicher)
        if v_:
            self.sprechen(v_, auftakt="skeptisch", mensch=text, t_ende=t_ende, woertlich=True); self.aktiv = time.monotonic(); return
        da = SEHEN.SICHT.get("person") if SEHEN else None
        if da and da != "?":
            import difflib
            for w in set(re.findall(r"\b[A-ZÄÖÜ][\wäöüß]{2,}\b", text)):
                if w != da and difflib.SequenceMatcher(None, w.lower(), da.lower()).ratio() >= 0.72:
                    text = re.sub(rf"\b{re.escape(w)}\b", da, text)
        self.letzter_sicher = sicher
        if self.dialog and self.dialog.get("art") == "aus_sicher" and not bestaetigt and self.dialog_antwort(text, t_ende): return
        if (bestaetigt or aus_gemeint(text)) and (bestaetigt or musik is None or not musik.befehl(text, self.musik_an())):
            Momo.ausschalten(self, text, t_ende, bestaetigt); return
        if (getattr(self, "vorfuehr", False) or VORFUEHR_AN.search(text)) and self.vorfuehren(text, t_ende): return      # Vorführ-Modus an/aus, Vorstellung
        if (self.dolmetsch or DOLMETSCH_START.search(text)) and not self.bockig_seit and self.dolmetschen(text, t_ende): return
        if (getattr(self, "lektion", None) or (unterricht and UNTERRICHT_AN and unterricht.will_unterricht(text))) and not self.bockig_seit and not self.dolmetsch and self.unterrichten(text, t_ende): return
        if unterricht and not getattr(self, "lektion", None) and not self.bockig_seit and unterricht.LERN_FRAGE.search(text):
            a_ = self.lernstand_auskunft(text)
            if a_:
                print("  Lernstand gefragt", flush=True); self.sprechen(a_, mensch=text, t_ende=t_ende, woertlich=True); return
        if re.fullmatch(r"\W*(hey |hallo |he |na )?momo\W*", text, re.I) and not self.bockig_seit and not self.merken_frage:
            if time.monotonic() - getattr(self, "frisch_wach", 0.0) < 60:
                wer_ = Momo.stimme_jetzt(self) or (SEHEN.SICHT.get("person") if SEHEN is not None and SEHEN.SICHT.get("gesicht") else None)
                self.sprechen(ruf_wach_satz(wer_ if wer_ not in (None, "?") else None), auftakt="neugierig", mensch=text, t_ende=t_ende); return
            self.sprechen(wahl(S_RUF), auftakt="neugierig", mensch=text, t_ende=t_ende); return
        # Sprache der Antwort: a) jemand bittet darum („Sprich Englisch“), das bleibt bis zur nächsten Bitte oder 10 min Pause;
        # b) er wird in einer Sprache angesprochen, dann antwortet er in dieser. Sonst Deutsch.
        if time.monotonic() - self.letzte > SPRACHE_FEST_DAUER: self.sprache_pause()
        bitte = sprach_bitte(text)
        if bitte == "vi" and not self.kann_vi():
            print("  Sprache auf Bitte: vi – Stimme nicht bereit")
            self.sprechen(S_VI_FEHLT[0], auftakt="verlegen", mensch=text, t_ende=t_ende); return
        if bitte:
            self.rede_sprache, self.sprache_fest = bitte, bitte != "de"
            print(f"  Sprache auf Bitte: {bitte}")
            if bitte == "vi" and getattr(self.stimme, "vi", None): self.stimme.vi.vorwaermen()
        elif not self.sprache_fest:
            gehoert = getattr(self, "sprache", "de")
            gehoert = gehoert if gehoert in SYSTEM_SPRACHE or gehoert == "vi" else "de"
            lp_ = hoer.LETZTE.get("logprob") if hasattr(hoer, "LETZTE") else None
            neu = sprach_wechsel(self.rede_sprache, gehoert, getattr(self, "fremd_vorher", None), lp_, len(re.findall(r"\w+", text)))
            # Vietnamesisch auch bei Bekannten (sim_vi V1/V4:
            # ein Bekannter sprach Vietnamesisch, Momo blieb deutsch). Die Regel vom 23.11. galt Whispers englischer Übersetzung deutscher
            # Sätze; Vietnamesisch gilt nur mit vietnamesischen Zeichen im Text oder sicherem zweiten Durchgang (FLEURS 15.11.: 0 von 147
            # deutschen Sätzen verdächtig).
            if neu not in ("de", "vi", self.rede_sprache) and not self.fremd_wechsel_erlaubt():
                print(f"  (Sprache {neu} gehört, aber von einem Bekannten: Bekannte wechseln die Sprache nur auf Bitte)", flush=True)
                neu = self.rede_sprache
            self.fremd_vorher = (gehoert, time.monotonic()) if gehoert != "de" else None
            if neu != self.rede_sprache: print(f"  Sprache der Antwort: {self.rede_sprache} → {neu}")
            self.rede_sprache = neu
        if hasattr(hoer, "AKTIV"): hoer.AKTIV = self.rede_sprache
        if self.bockig_seit:                                # bockig: er redet nicht, bis sich jemand entschuldigt
            if ENTSCHULDIGUNG.search(text):
                self.bockig_seit, self.schmoll_n = 0.0, 0; self.laune = min(1.0, self.laune + 0.2)
                self.szene = ("Du warst eben bockig, weil dich jemand beleidigt hat. Er hat sich entschuldigt, jetzt ist es wieder gut.", time.monotonic())
                print("  Zustand: versöhnt"); E("zustand", "versöhnt")
                self.sprechen(S_VERSOEHNT[0], auftakt="erleichtert", mensch=text, t_ende=t_ende); return
            print("  Zustand: bockig, antwortet nicht"); E("zustand", "bockig: antwortet nicht")
            self.g.zeige("schmollen", immer=True); self.senden({"t": "gaze", "x": random.choice([-0.8, 0.8]), "y": -0.2}); return
        if BELEIDIGUNG.search(text) and sicher:
            self.laune = max(0.0, self.laune - 0.3)
            print("  Zustand: bockig (beleidigt)"); E("zustand", "bockig")
            self.sprechen(LAUTE.get("wuetend", "Pff.") + " " + S_BOCKIG[0], auftakt="wuetend", mensch=text, t_ende=t_ende)
            self.bockig_seit = time.monotonic(); self.g.zeige("schmollen", immer=True)      # beim Satz wütend, danach beleidigt und weggedreht
            self.senden({"t": "gaze", "x": random.choice([-0.8, 0.8]), "y": -0.2}); return
        if HOERTEST.search(text) and len(text.split()) <= 5:
            threading.Thread(target=self.hoertest, kwargs={"leise": bool(HOERTEST_LEISE.search(text))}, daemon=True).start(); return
        # Bitte um einen Witz geht vor einer offenen oder alten Rückfrage (
        # dann aber nix“; sim_witz: bei offener Musik-Rückfrage wurde „Erzähl mal einen Witz“ als Musikrichtung „erzähl witz“ gesucht, bei
        # jeder anderen gespeicherten Rückfrage – auch abgelaufen – ging der Satz ans Gehirn). Nur das kurze „Noch einen!“ wartet, solange
        # eine Rückfrage offen ist (könnte die Antwort darauf sein).
        if ((self.sprache or "de") == "de" and time.monotonic() - getattr(self, "witz_t", -1e9) < WITZ_NOCH_S and not self.dialog_offen()
                and witz_nicht_gehoert(text)):
            self.witz_erzaehlen(text, t_ende, nochmal=True); return          # „Ich hab nichts gehört“ kurz nach dem Witz
        if (self.sprache or "de") == "de" and witz_bitte(text, time.monotonic() - getattr(self, "witz_t", -1e9) < WITZ_NOCH_S and not self.dialog_offen()):
            self.witz_erzaehlen(text, t_ende); return
        if sicher and not self.dialog and Momo.tier_antwort(self, text, t_ende): return     # „Minka.“ auf „Wie heißt sie denn?“ (tier_fragen)
        if (self.sprache or "de") == "de" and not self.dialog and BILD["da"]:      # „Ich zeig dir deine Beine“, „Das sind deine Beine“
            if sicher and self.tier_zeigen(text, t_ende): return       # „Das ist Coco, unser Papagei“: Tier ansehen und beim Namen merken
            if SEHEN and hinschauen.WIEDER_HER.search(text): SEHEN.SICHT["blick_ding"] = None       # „Schau mich wieder an“: normal weiter
            if SEHEN and selbstbild.gemeint(text) and self.selbst_sehen(text, t_ende): return      # „Hier, das bist du selber“
            if sicher and SEHEN and hinschauen.gemeint(text) and self.dahin_schauen(text, t_ende): return
            z_art, z_ding = zeig_satz(text)
            if z_ding and self.zeigen(text, z_art, z_ding, t_ende): return
        if STIMME_LERNEN.search(text) and sicher and not self.gast and STIMMEN is not None and hasattr(STIMMEN, "einlernen"):
            wer = SEHEN.SICHT.get("person") if SEHEN and SEHEN.SICHT.get("gesicht") else None
            if wer in (None, "?"):
                print("  Stimme lernen: Gesicht nicht erkannt, bittet vor die Kamera")
                self.sprechen(S_STIMME_SEHEN[0], auftakt="neugierig", mensch=text, t_ende=t_ende); return
            self.dialog = {"art": "stimme_lernen", "name": wer, "v": [], "t": time.monotonic()}
            STIMMEN.LETZTER["v"] = None                    # der Satz mit der Bitte zählt nicht mit
            print(f"  Stimme lernen: {wer} (am Gesicht erkannt), wartet auf {STIMMEN.EINLERN_SAETZE} Sätze"); E("merken", f"Stimme lernen: {wer} spricht {STIMMEN.EINLERN_SAETZE} Sätze")
            self.sprechen(S_STIMME_LOS[0].format(n=wer), auftakt="freude", mensch=text, t_ende=t_ende); return
        if self.dialog and self.dialog.get("art") in ("stimme_lernen", "vergessen_sicher", "vergiss_eintrag", "geraeusch_name", "aus_sicher", "tv_vergessen") and self.dialog_antwort(text, t_ende): return     # jeder Satz zählt, auch „Merk dir …“
        if self.dialog and self.dialog.get("art") in ("geraeusch_umlernen", "geraeusch_vergessen", "geraeusch_umbenennen") and self.dialog_antwort(text, t_ende): return     # jeder Satz zählt, auch „Merk dir …“
        if self.dialog and self.dialog.get("art") == "person_umbenennen" and self.dialog_antwort(text, t_ende): return
        if GERAEUSCHE_AN and sicher and not self.dialog:      # Geräusche: „merk dir das Geräusch“, „so klingt unser …“, „was hörst du?“; Gegenstand richtigstellen
            mg_, ohr_ = GERAEUSCH_MERKEN.search(text), getattr(self, "geraeusch_ohr", None)
            if self.geraeusch_richtigstellen(text, t_ende): return
            if not mg_ and ohr_ is not None and GERAEUSCH_HOERST.search(text):
                na_ = geraeusch_antwort(text); bild_ = ohr_.klangbild()
                if bild_ is None: self.sprechen(S_GERAEUSCH_KEINS[0], mensch=text, t_ende=t_ende, woertlich=True); return
                if na_: self.geraeusch_lernen(na_[0], bild_, text, t_ende, art=na_[1]); return
                self.dialog = {"art": "geraeusch_name", "bild": bild_, "t": time.monotonic()}
                self.sprechen(S_GERAEUSCH_WIE[0], auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return
            if mg_ and ohr_ is not None:
                bild_ = ohr_.klangbild(); n_ = mg_.group("n") or mg_.group("n2")
                if bild_ is None and mg_.group("n2") is None: self.sprechen(S_GERAEUSCH_KEINS[0], mensch=text, t_ende=t_ende, woertlich=True); return
                if bild_ is not None and n_: self.geraeusch_lernen(n_, bild_, text, t_ende); return
                if bild_ is not None:
                    self.dialog = {"art": "geraeusch_name", "bild": bild_, "t": time.monotonic()}
                    self.sprechen(S_GERAEUSCH_WIE[0], auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return
            if GERAEUSCH_FRAGE.search(text) and ohr_ is not None:
                gz_ = self.geraeusch
                if gz_["name"] and time.monotonic() - gz_["name_t"] < GERAEUSCH_GILT_S:
                    gz_["zuletzt"] = {"name": gz_["name"], "bild": ohr_.klangbild(), "t": time.monotonic()}
                    self.sprechen(S_GERAEUSCH_HOERT[0].format(n=gz_["name"]), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return
                bild_ = ohr_.klangbild()
                if bild_ is not None and not self.gast:
                    self.dialog = {"art": "geraeusch_name", "bild": bild_, "t": time.monotonic()}
                    self.sprechen(wahl(S_GERAEUSCH_FRAGE), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return
            mk_ = KEIN_DING.search(text)
            if mk_ and self.ding_richtig(mk_.group("alt"), mk_.group("neu"), text, t_ende): return
        if sicher and self.loesch_bitte(text, t_ende): return            # einen Menschen löschen: erst Rückfrage
        if sicher and self.ort_befehl(text, t_ende): return              # „du bist zuhause“, „wir sind hier bei …“
        mk, vg = MERK_SATZ.search(text), VERGISS.search(text)
        # „Merk dir das.“ ohne Inhalt meint den Satz davor (vorher legte er „das bitte.“ ab oder wartete auf die Gesprächspause)
        merk_satz = mk.group(1).strip().rstrip(".!") + "." if mk else None
        if (merk_satz and MERK_LEER.match(merk_satz)) or (not mk and not vg and MERK_DAS.search(text)):
            merk_satz, mk = self.satz_davor(), True
            if not merk_satz and sicher and not self.gast:
                print("  Merken auf Bitte: „das“ gesagt, aber kein Satz davor: fragt nach")
                self.sprechen(S_MERK_NICHTS[0], auftakt="neugierig", mensch=text, t_ende=t_ende); return
        if (mk or vg) and sicher and not self.gast and not GEWOHNHEIT.search(text):
            wer = (SEHEN.SICHT.get("person") if SEHEN else None)
            if wer in (None, "?"): wer = self.kennt_wohl()
            if getattr(self, "letzte_konsole", False): wer = konsole_person() or wer      # getippt: der Angemeldete, nicht das Gesicht vor der Kamera
            if mk and not vg and mehrere_im_raum() and not getattr(self, "letzte_konsole", False):
                # Name am falschen Gesicht, Besucher veralbert Momo. Mit mehreren Menschen im Raum gilt nur eine deutlich erkannte
                # Stimme als Absender; sonst merkt er sich nichts (getippt in der Live-Ansicht geht immer).
                st_ = Momo.stimme_jetzt(self)
                if not (st_ and stimme_deutlich()):
                    print(f"  Merken auf Bitte: mehrere Menschen im Raum, Absender nicht sicher (Stimme {st_ or 'nicht erkannt'}, {stimme_wert():.2f}): nicht gemerkt")
                    E("merken", "Auf Bitte, aber mehrere Menschen im Raum und Absender nicht sicher: nicht gemerkt")
                    self.sprechen(wahl(S_MERK_UNSICHER), auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True); return
                wer = st_
            if (not wer or wer == "?") and mk and merk_satz:   # Sprecher nicht erkannt: fragen, von wem es ist (löschen bleibt Bekannten vorbehalten)
                self.dialog = {"art": "merk_wer", "satz": merk_satz, "t": time.monotonic()}
                print(f"  Merken auf Bitte: Sprecher nicht erkannt, fragt nach dem Namen („{merk_satz[:60]}“)"); E("merken", "Auf Bitte, Sprecher nicht erkannt: fragt, von wem")
                self.sprechen(S_MERK_WER[0], auftakt="neugierig", mensch=text, t_ende=t_ende); return
            import wiki
            w = self.mem.wiki
            if mk:                                          # „Momo, merk dir, dass der Schlüssel im Flur liegt“
                self.merk_ablegen(wer, merk_satz)
                self.sprechen(wahl(S_GEMERKT_SATZ), auftakt="stolz", mensch=text, t_ende=t_ende); return
            rest = re.sub(r"^(das|dass|es|den eintrag|die sache|was ich gesagt habe|das wieder|das bitte)\b[\s,.!]*", "", vg.group(1).strip(), flags=re.I).strip(" .!")
            ziel = []
            if len(wiki._woerter(rest)) >= 1:               # „vergiss, dass ich Kaffee schwarz trinke“: den besten Treffer
                ziel = [z for z in w.suchen(rest, (wer,) if wer and wer != "?" else (), n=1, nur_treffer=True)]
            elif self.zuletzt_gelernt:                      # „vergiss das“: was er zuletzt gelernt hat
                ziel = [z for z in w.alle() if z["id"] in self.zuletzt_gelernt and z.get("ersetzt_durch") is None]
            if not ziel:
                self.sprechen(S_VERGISS_NICHTS[0], auftakt="verwirrt", mensch=text, t_ende=t_ende); return
            kurz = ziel[0]["text"].split(": ", 1)[-1].rstrip(".")
            self.dialog = {"art": "vergiss_eintrag", "ids": [z["id"] for z in ziel], "text": kurz, "t": time.monotonic()}
            print("  Vergessen auf Bitte: fragt zurück – " + " | ".join(z["text"] for z in ziel)); E("merken", "Vergessen verlangt: " + ziel[0]["text"] + " – Rückfrage")
            self.sprechen(S_EINTRAG_SICHER[0].format(t=kurz), auftakt="nachdenklich", mensch=text, t_ende=t_ende, woertlich=True)
            if self.dialog: self.dialog["t"] = time.monotonic()
            return
        if GEWOHNHEIT.search(text) and sicher and len(re.findall(r"\w+", text)) >= 5 and not self.gast:
            wer = (SEHEN.SICHT.get("person") if SEHEN else None)
            if wer in (None, "?"): wer = self.kennt_wohl()
            if wer and wer != "?":
                import wiki
                satz = re.sub(r"^\W*(hey )?momo\W+", "", text, flags=re.I).strip()
                satz = satz[0].upper() + satz[1:] if satz else text
                self.mem.wiki.lernen(" ".join(wiki._woerter(satz)[:3]) or "Gewohnheit", f"{wer} hat dir beigebracht: {satz}", art="gewohnheit", von=wer, sicher=1.0)
                print(f"  Gewohnheit gelernt (von {wer}): {satz}"); E("merken", f"Gewohnheit: {satz}")
                self.sprechen(wahl(S_GEWOHNHEIT), auftakt="stolz", mensch=text, t_ende=t_ende); return
            self.sprechen(S_GEWOHNHEIT_NEIN[0], auftakt="skeptisch", mensch=text, t_ende=t_ende); return
        if self.dialog_antwort(text, t_ende): return        # Antwort auf Momos Rückfrage (Musikrichtung, welche Playlist, wann erinnern)
        if self.laut_befehl(text, t_ende): return
        if self.musik_urteil(text, t_ende): return           # „Das gefällt mir“, „Was läuft da gerade?“, während er Musik spielt
        if self.musik_befehl(text, t_ende): return
        if sicher and gestik_sprache(self, text, t_ende): return    # „Momo, wink mal“, „gib mir die Hand“, „nick mal“ (gestik_anschluss)
        if sicher and self.routine_befehl(text, t_ende): return     # „Morgenroutine an“, „Fass mir abends den Tag zusammen“
        if sicher and self.post_fragen(text, t_ende): return        # „Hast du Post für mich?“, „Was steht morgen im Kalender?“
        if self.alltag_befehl(text, t_ende, sicher): return   # Timer, Wecker, Erinnerung, Nachricht, Liste, Tagesüberblick
        aus_ = bestaetigt or aus_gemeint(text)
        if aus_ and not bestaetigt: Momo.ausschalten(self, text, t_ende); return
        if aus_ or SCHLAF_BITTE.search(text) or gruss_zeit(text) == "nacht":      # „Gute Nacht“, „Nacht“, „Schlaf gut“
            Momo.zur_ruhe(self, text, t_ende, aus_); return
        if NAME_FRAGE.search(text):                         # „Wie heiße ich?“: sicher aus dem Wiedererkennen, nicht geraten
            p_ = SEHEN.SICHT.get("person") if SEHEN else None
            if p_ in (None, "?"): p_ = self.kennt_wohl()
            if p_ and p_ != "?" and not self.gast:
                self.sprechen(wahl(S_NAME).format(p=p_), auftakt="frech", mensch=text, t_ende=t_ende); return
        m = mimik(text)
        if m:                                               # Mimik auf Zuruf: sofort, ohne Sprachmodell
            print(f"  Mimik auf Zuruf: {m[0]}")
            self.sprechen(LAUTE.get(m[0]) or f"So sehe ich {m[1]} aus.", auftakt=m[0], mensch=text, t_ende=t_ende)
            self.g.zeige(m[0], immer=True); self.aktiv = time.monotonic(); return
        if ruhe_bitte(text):                                # „Sei still“, „Hör auf“: zehn Minuten nur noch auf „Momo“ hören
            self.ruhe_bis = time.monotonic() + RUHE_DAUER
            print("  Ruhe: Momo ist 10 Minuten still (nur „Momo“ weckt ihn)")
            self.sprechen(wahl(S_RUHE), mensch=text, t_ende=t_ende); return
        text, fest = self.namen_fluss(text, sicher)
        # Mit wem spricht er gerade? Daran hängt, wem das Gelernte gehört. Stimme vor Bild: die erkannte
        # Stimme dieses Satzes entscheidet; sonst das bekannte Gesicht, wenn die Tonhöhe nicht dagegen spricht; sonst die Stimme von eben.
        p_bild = SEHEN.SICHT.get("person") if SEHEN else None
        p = self.stimme_jetzt() or (p_bild if p_bild not in (None, "?") and not self.fremde_stimme(p_bild) else None)
        if p is None and p_bild in (None, "?") and self.stimme_person[0] and time.time() - self.stimme_person[2] < 60: p = self.stimme_person[0]
        if p and p_bild not in (None, "?") and p != p_bild: print(f"  (Es spricht {p} – an der Stimme erkannt –, im Bild ist {p_bild})")
        if p not in (None, "?"):
            if self.gespraechspartner and p != self.gespraechspartner:           # Wechsel: erst das Bisherige ablegen
                threading.Thread(target=self.lernen, args=("Wechsel der Person", self.gespraechspartner), daemon=True).start()
            self.gespraechspartner = p
        if fest: self.sprechen(fest, mensch=text, t_ende=t_ende); return
        if fueller and FUELLER_AN and self.stimme and not self.denkt.locked():
            # Füllwort sofort, während Qwen3 denkt (eigenes spricht-Signal)
            threading.Thread(target=self.stimme.sag, args=(random.choice(FUELLER),), daemon=True).start()
        elif fueller and FLOSKEL_AN and self.stimme and not self.nur_text() and not Momo.gast_still(self):
            Momo.floskel_planen(self, text)
        if self.stimme_fragen(text, t_ende): return          # „Wer spricht da?“, „Erkennst du die Stimme?“
        if self.wo_frage(text, t_ende): return               # „Wo ist mein Handy?“ ohne Server aus der Kamera
        if self.telefon_schauen(text, t_ende): return        # „Momo, hier am Telefon“: wen erkennt er auf dem Bildschirm?
        if self.vorlesen(text, t_ende): return               # „Momo, lies das vor“, „Was steht auf dem Zettel?“
        if BILD["da"] and not BILD["an"] and SCHAU.search(text):       # „Was ist das?“: Bild-Gehirn laden, dabei nicht stumm bleiben
            wechsel = threading.Thread(target=gehirn_wechseln, args=(LLM_BILD,), daemon=True); wechsel.start()
            self.sprechen(wahl(S_SCHAU), auftakt="neugierig")
            wechsel.join(60)
        if BILD["an"]: BILD["bild_bis"] = time.monotonic() + BILD_HALTEN if SCHAU.search(text) else BILD["bild_bis"]
        # Wetter: Messwert und Vorhersage vom Deutschen Wetterdienst für Momos Standort oder den genannten Ort (wetter.py).
        # Klappt das nicht (kein Netz, Ort unbekannt, Ausland ohne Station), geht die Frage wie bisher in die Internetsuche.
        wo = wetter.frage(text) if wetter else None
        if wo is not None and (wo or SUCH_ORT):
            wt = wetter.auskunft(wo or SUCH_ORT)
            if wt:
                print(f"  Wetter abgerufen für {wo or SUCH_ORT} (Deutscher Wetterdienst)")
                E("web", f"Wetter|{wo or SUCH_ORT}: Deutscher Wetterdienst|https://brightsky.dev"); M("Wetter", "Deutscher Wetterdienst über Bright Sky", "Internet")
                self.wetter_ergebnis = zahlen_ausschreiben(wt)
                self.tat = (f"Du hast gerade das Wetter für {wo or SUCH_ORT} nachgesehen", time.time())
                self.antworten(text, t_ende=t_ende); return
        q = such_anfrage(text)
        if q: q = self.such_folge(q, text)
        if q and not wissen.SUCHE and SUCH_BITTE.search(text):
            self.sprechen(S_SUCHE_FEHLT[0], auftakt="verlegen", mensch=text, t_ende=t_ende); return
        if q and wissen.SUCHE and self.rede_sprache == "de":
            if not self.recherche(q, text, t_ende): return
        self.bild_gefragt = None
        antwort = self.antworten(text, t_ende=t_ende)
        if getattr(self, "bild_gefragt", None) and BILD_UNSICHER.search(antwort or ""):      # lokal nicht erkannt: zweiter Blick mit dem großen Gehirn
            self.bild_nachfragen(text, self.bild_gefragt, antwort or "")
        self.bild_gefragt = None
        self.nachlauf_los()                                # was das große Gehirn per Werkzeug angestoßen hat (Musik starten …)
        if p not in (None, "?") and self.alltag and (self.alltag.d["nachrichten"] or self.alltag.d["termine"]):
            self.ausrichten(p)                             # hinterlassene Nachrichten und verpasste Erinnerungen für diesen Menschen
        if MERK_BITTE.search(text):                        # „Merk dir, dass …“: sofort ablegen, nicht erst in der Pause
            threading.Thread(target=self.lernen, args=("auf Bitte",), daemon=True).start()
        # Redet jemand mit ihm, den er nicht kennt, und er hat noch nicht gefragt: jetzt nach dem Namen fragen
        # (die Begrüßung beim Auftauchen des Gesichts fällt aus, wenn schon ein Gespräch läuft).
        if SEHEN and not self.gast and not self.merken_frage and SEHEN.SICHT.get("person") == "?" and not self.kennt_wohl() \
                and SEHEN.SICHT.get("gesicht") and time.monotonic() - self.unbekannt_gefragt > UNBEKANNT_PAUSE:
            self.unbekannt_gefragt = time.monotonic()
            self.sprechen(wahl(S_UEBRIGENS), auftakt="neugierig")
        elif not self.gast and not self.merken_frage and stimme_fremd() and not (SEHEN and SEHEN.SICHT.get("gesicht")) and not self.kennt_wohl() \
                and not getattr(self, "lektion", None) and not telefon_an(self) and time.monotonic() - self.unbekannt_gefragt > UNBEKANNT_PAUSE:
            self.unbekannt_gefragt = time.monotonic(); self.name_gefragt_t = time.time()
            print("  Kennenlernen: fremde Stimme ohne Gesicht spricht mit Momo: fragt, wer da spricht"); E("info", "fremde Stimme: fragt, wer spricht")
            self.sprechen(wahl(S_WER_STIMME), auftakt="neugierig")

    def kennt_wohl(self):
        """Spricht hier wahrscheinlich jemand, den Momo kennt, auch wenn das Gesicht gerade als unbekannt gilt?
        Ja, wenn er die Stimme erkannt hat (letzte 60 s) oder in den letzten 2 Minuten ein bekanntes Gesicht gesehen hat.
        Sind mehrere Menschen im Raum, zählt nur die Stimme dieses Satzes: das unbekannte Gesicht ist dann wohl ein anderer Mensch
       ."""
        if mehrere_im_raum(): return Momo.stimme_jetzt(self)
        if self.stimme_person[0] and time.time() - self.stimme_person[2] < 60: return self.stimme_person[0]
        if SEHEN and time.time() - SEHEN.SICHT.get("bekannt_t", 0) < 120: return SEHEN.SICHT.get("bekannt_wer")
        return None

    def lage(self):
        monat = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"][time.localtime().tm_mon - 1]
        # mit Datum
        t = time.strftime(f"%A, %-d. {monat} %Y, %H:%M Uhr").replace("Monday", "Montag").replace("Tuesday", "Dienstag").replace("Wednesday", "Mittwoch") \
            .replace("Thursday", "Donnerstag").replace("Friday", "Freitag").replace("Saturday", "Samstag").replace("Sunday", "Sonntag")
        g = SEHEN.SICHT["gesicht"] if SEHEN else None
        p = SEHEN.SICHT.get("person") if SEHEN else None
        nah = ", ganz nah" if g and g["groesse"] > 0.25 else ""
        if not (g and time.time() - g["t"] < 3):
            hinten = SEHEN and SEHEN.SICHT.get("menschen") and time.time() - SEHEN.SICHT.get("dinge_t", 0) < 6
            sicht = "Du siehst einen Menschen, aber sein Gesicht nicht." if hinten else "Du siehst gerade niemanden."
        elif p and p != "?": sicht = f"Du sprichst gerade mit {p}. {p} steht vor dir{nah}."
        elif p == "?": sicht = f"Vor dir ist jemand{nah}, den du noch nicht kennst."
        elif self.gast: sicht = f"Du siehst eine Person vor dir{nah}."
        else: sicht = f"Du siehst eine Person vor dir{nah}, das Gesicht erkennst du noch nicht sicher."
        if SEHEN and g and time.time() - g["t"] < 3:
            aus, andere = SEHEN.SICHT.get("ausdruck"), SEHEN.SICHT.get("andere")
            if aus: sicht += f" Das Gesicht sieht {aus} aus."
            import leute
            sicht += leute.satz(andere if andere and time.time() - andere["t"] < 5 else None,
                                SEHEN.SICHT.get("menschen", 0) if time.time() - SEHEN.SICHT.get("dinge_t", 0) < 30 else 0)
        if SEHEN and time.time() - SEHEN.SICHT.get("dinge_t", 0) < 6 and SCHAU.search(getattr(self, "letzter_text", "")):
            import dinge
            ds = dinge.satz(SEHEN.SICHT.get("dinge") or [])
            sicht += f" Gegenstände, die du gerade siehst: {ds}." if ds else " Du siehst gerade keinen Gegenstand, den du kennst."
        if filmt_wohl(self):                             # aus Handy im Bild + Mensch vor ihm (siehe filmt_wohl)
            sicht += (f" {p if p and p != '?' else 'Jemand'} hält gerade ein Handy in deine Richtung: Du wirst wahrscheinlich gefilmt oder fotografiert"
                      " (was die Kamera als Gerät in der Hand sieht, ist das Handy).")
        sn, sa, st = self.stimme_person
        hoert = f" Die Stimme gerade erkennst du: {sn}." if sn and time.time() - st < 30 and sn != p else ""
        if hoert and p and p != "?" and self.stimme_jetzt() == sn:      # im Bild ist p, diesen Satz sprach aber sn: mit sn reden, nichts von p auf ihn übertragen
            sicht = sicht.replace(f"Du sprichst gerade mit {p}. ", "")
            hoert = f" Es spricht aber {sn} (an der Stimme erkannt), nicht {p}. Antworte {sn}; was du über {p} weißt, gilt nicht für {sn}."
        fs_ = self.fremde_stimme(p) if p and p != "?" else ""
        if fs_ and not hoert:                            # jemand anderes spricht, während p im Bild ist
            sicht = sicht.replace(f"Du sprichst gerade mit {p}. ", "")
            hoert = (f" Die Stimme, die du gerade hörst, gehört nicht {p}: sie ist deutlich {fs_}. Es spricht jemand anderes, den du gerade nicht siehst. "
                     f"Sprich ihn nicht als {p} an. Weißt du nicht, wer es ist, frag freundlich, wer da spricht.")
        gz_ = getattr(self, "geraeusch", None)
        if gz_ and gz_.get("name") and time.monotonic() - gz_["name_t"] < GERAEUSCH_GILT_S:      # er hört gerade etwas, das er kennt
            hoert += f" Du hörst gerade: {gz_['name']}." + (" Das ist der andere Roboter im Haus." if ROBOTER_NAME.search(gz_["name"]) else "")
        laune = "richtig gut gelaunt" if self.laune > 0.75 else "etwas geknickt" if self.laune < 0.35 else "gut drauf"
        gz_a = getattr(getattr(self, "g", None), "zuletzt", None) if not getattr(self, "schmollt", False) else "schmollen"
        gesicht_ = gesicht_lage(gz_a, getattr(self, "gesicht_grund", None))
        if gz_a in GESICHT_GEKNICKT: laune = "gerade nicht gut drauf"      # sonst stünde „gut drauf“ neben einem schmollenden Gesicht
        sprach = (" Der Mensch spricht gerade Vietnamesisch. Du verstehst es, kannst es aber noch nicht aussprechen: antworte auf Deutsch."
                  if getattr(self, "sprache", "de") == "vi" and not self.kann_vi() else "")
        ant = ""
        if self.ant is not None and len(getattr(self.ant, "da", [])) < 2 and re.search(r"antenne|wackel|fühler", getattr(self, "letzter_text", ""), re.I):
            ant = " Deine Antennen bewegen sich gerade nicht (die Servos antworten nicht). Behaupte nicht, dass sie wackeln."
        wach = int((time.monotonic() - getattr(self, "start_t", time.monotonic())) / 60)
        tat = getattr(self, "tat", None)
        selbst = " Was du gerade tust: zuhören und zuschauen." + (f" Eingeschaltet bist du seit {wach} Minuten." if wach < 600 else "")
        if not laufen_frei(): selbst += " Mit den Beinen gehst du gerade nicht."
        if tat and time.time() - tat[1] < 6 * 3600:
            selbst += f" Zuletzt getan (um {time.strftime('%H:%M', time.localtime(tat[1]))} Uhr): {tat[0]}"
        sz = getattr(self, "szene", None)                 # was eben mit ihm los war, damit er es erklären kann
        szene = f" {sz[0]}" if sz and time.monotonic() - sz[1] < 180 else ""
        # Ort und Sommer-/Winterzeit dazu (
        # kennen und immer korrekt antworten“). Die Uhr kommt vom Jetson (Zeitzone des Systems), der Ort aus den Einstellungen.
        t += f" ({'Sommerzeit' if time.localtime().tm_isdst > 0 else 'Winterzeit'})" + (f". Du stehst gerade in {SUCH_ORT}" if SUCH_ORT else "")
        # Zuhause oder unterwegs. Der Ort kommt aus
        # den Einstellungen (Standort = Zuhause); ob er den Raum an seinen Gegenständen wiedererkennt, aus dem letzten Raum-Blick.
        rk = BILD.get("raum_kennt") or ("", [], 0)
        frisch = time.time() - rk[2] < 3600

        # wenn er mal woanders ist“. Ob er zuhause ist, sagt zuerst das Netz, in dem er hängt (ort.py), sonst die Einstellungen.
        oa, on = ort_stand()
        if zuhause_jetzt():
            t += f". Hier bist du zuhause: Du wohnst hier ({wohnt()}), der Raum, in dem du stehst, ist dein Zuhause"
            if oa == "zuhause": t += "; du hängst in deinem Heimnetz"
            if frisch and rk[0] == "ja": t += " (du erkennst den Raum wieder, zum Beispiel an: " + ", ".join(rk[1]) + ")"
        elif SUCH_ORT and ZUHAUSE:
            t += ". Du bist unterwegs, nicht zuhause"
            if oa == "bekannt": t += f": Du bist {on} (du erkennst den Ort am Netz wieder)"
            elif oa == "fremd": t += ": Du hängst in einem Netz, das du nicht kennst. Wo genau du bist, weißt du nicht; fragt dich jemand, sag das und frag, wo ihr seid"
            t += f". Dein Zuhause ist {wohnt()}"
            if frisch and rk[0] == "nein": t += ". Den Raum, in dem du stehst, kennst du noch nicht"
        # Fernseher wahrnehmen, aber nicht ansprechen (
        # Menschen im TV antworten ihm natürlich nicht.“): steht in seiner Lage, so kann er auch sagen, dass gerade ein Film läuft.
        if SEHEN and hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft(20):
            sicht += (" Vor dir läuft ein Fernseher oder Bildschirm, darauf " + ("ist ein Mensch" if (SEHEN.SICHT.get("schirm_n") or 1) == 1 else "sind Menschen")
                      + " zu sehen. Das ist ein Film oder Video: Die Menschen dort sehen und hören dich nicht und antworten dir nicht. Du sprichst sie nicht an.")
        elif time.monotonic() < self.medien_bis:
            sicht += " Im Raum läuft gerade Sprache aus einem Fernseher, Video oder Radio. Sie gilt nicht dir."
        bz_ = ""
        if BEZIEHUNG and VERTRAUT_AN and not self.gast:      # wie vertraut er mit dem Menschen ist und was sie zusammen erlebt haben (N-2)
            try:
                wer_ = self.stimme_jetzt() or (p if p and p != "?" and not fs_ else None)
                h_ = BEZIEHUNG.hinweis(wer_) if wer_ else ""
                if h_: bz_ = " " + h_
            except Exception as e: print("  Vertrautheit:", repr(e)[:100])
        return f"{t}. {sicht}{instrument_lage(self, time.monotonic())}{hoert} Du bist {laune}{' und ein bisschen müde' if self.muede else ''}.{gesicht_}{bz_}{selbst}{szene}{ant}{sprach}"

    def kann_vi(self):
        return self.stimme is not None and getattr(self.stimme, "vi", None) is not None and self.stimme.vi.verfuegbar()

    def recherche(self, q, text, t_ende=None, gruendlich=None):
        """Im Internet nachschauen: erst Rückmeldung, dann suchen; die Treffer gehen mit der nächsten Antwort ans Sprachmodell.
        → True, wenn Treffer da sind (dann folgt self.antworten), sonst hat Momo schon gesagt, warum nicht."""
        if not wissen.SUCHE:
            self.sprechen(S_SUCHE_FEHLT[0], auftakt="verlegen", mensch=text, t_ende=t_ende); return False
        self.sprechen(wahl(S_SUCHE_START), auftakt="nachdenklich", mensch=text, t_ende=t_ende)
        schwarz = (SEHEN.namen() if SEHEN else []) + self.mem.personen()
        gross = fern_gehirn() is not None and not self.gast
        if gruendlich is None: gruendlich = gross or bool(GRUENDLICH.search(text))
        r = wissen.suchen(q, schwarz, gruendlich, ereignis=E, platz=6000 if gross else 1800, frage=text)
        if "nicht erreichbar" not in r and "nicht eingerichtet" not in r and (not r.startswith("Suchergebnisse") or (gruendlich and "Aus den Seiten gelesen" not in r)):
            q2 = self.anfrage_anders(q, text)
            if q2:
                print(f"  Suche: zweiter Anlauf mit anderer Anfrage: {q2!r}  (erste: {q!r})")
                r2 = wissen.suchen(q2, schwarz, gruendlich, ereignis=E, platz=6000 if gross else 1800, frage=text)
                if r2.startswith("Suchergebnisse") and ("Aus den Seiten gelesen" in r2 or not r.startswith("Suchergebnisse")): r, q = r2, q2
        self.recherche_tief = bool(gruendlich and "Aus den Seiten gelesen" in r)
        M("Internetsuche", "SearXNG auf dem Jetson → Bing, DuckDuckGo, Wikipedia" + (", Seiten gelesen" if self.recherche_tief else ""), "Internet")
        messen("wissen", werkzeug="suchen", ok=r.startswith("Suchergebnisse"))
        if not r.startswith("Suchergebnisse"):
            self.sprechen(S_SUCHE_AUS[0] if "nicht erreichbar" in r else "Dazu habe ich im Internet nichts gefunden.", auftakt="verlegen", mensch=text)
            return False
        self.such_ergebnis = zahlen_ausschreiben(r)
        self.tat = (f"Du hast im Internet gesucht nach: {q}", time.time())
        self.letzte_suche = (q, time.time())
        return True

    def anfrage_anders(self, q, text):
        """Dieselbe Frage anders gestellt (für den zweiten Anlauf). Mit großem Gehirn schreibt es eine neue Anfrage (andere
        Wörter, eher Stichwörter); ohne bleiben nur die tragenden Wörter der ersten. → neue Anfrage oder None."""
        fg = None if self.gast else (fern_gehirn("wissen") or fern_gehirn())
        if fg:
            try:
                n = [{"role": "system", "content": "Du schreibst Suchanfragen für eine Suchmaschine. Antworte nur mit der Suchanfrage: höchstens acht Wörter, "
                      "ohne Anführungszeichen, ohne Erklärung."},
                     {"role": "user", "content": f"Der Mensch fragt: „{wissen.schwaerzen(text, (SEHEN.namen() if SEHEN else []) + self.mem.personen())}“\nDie Suchanfrage „{q}“ hat nichts Brauchbares gebracht.\n"
                      "[Aufgabe: Schreib eine andere Suchanfrage für dieselbe Frage: andere Wörter, Stichwörter statt Satz, den wichtigsten Eigennamen behalten.]"}]
                with _fern_anfrage(fg, {"messages": n, "temperature": 0.4, "max_tokens": 60, "stream": False,
                                        "chat_template_kwargs": {"enable_thinking": False}}, 4) as r_:
                    je = json.loads(r_.read().decode())
                neu = re.sub(r"<think>.*?</think>", "", je["choices"][0]["message"].get("content") or "", flags=re.S).strip().strip("„“\"'").splitlines()
                neu = " ".join((neu[0] if neu else "").split())[:120]
                if neu and 1 <= len(neu.split()) <= 12 and neu.lower() != q.lower(): return neu
            except Exception as e:
                print(f"  (andere Suchanfrage: großes Gehirn nicht da – {repr(e)[:80]})")
        kern = [w for w in re.findall(r"[\w-]+", q) if w.lower() not in SUCH_LEER and w.lower() not in wissen._FUELL and len(w) > 2]
        neu = " ".join(kern)
        return neu if kern and neu.lower() != q.lower() and len(kern) < len(q.split()) else None

    def such_folge(self, q, text):
        """Folgefrage ohne eigenen Inhalt („Das solltest du bei Google finden“, „such nochmal genauer“): nicht den Satz selbst
        suchte Momo wörtlich nach „solltest du in fidnen“ und bekam Beispielsätze und Erotik-Seiten.
        Mit großem Gehirn (eigener Server) schreibt es die Suchanfrage aus dem Gespräch; sonst gilt die letzte Suchanfrage,
        ergänzt um die neuen Wörter. Ohne vorherige Suche und ohne Inhalt: None (Momo antwortet ohne Suche)."""
        if not such_duenn(q): return q
        alt, t_alt = getattr(self, "letzte_suche", ("", 0.0))
        frisch = alt and time.time() - t_alt < SUCH_FOLGE_S
        neu_w = [w for w in re.findall(r"\w+", q) if w.lower() not in SUCH_LEER and len(w) > 2]
        fg = fern_gehirn("wissen") or fern_gehirn()
        if fg and (frisch or len(self.verlauf) >= 2) and not self.gast:
            try:
                verlauf = [m for m in self.verlauf[-6:] if isinstance(m.get("content"), str)]
                n = [{"role": "system", "content": "Du schreibst Suchanfragen für eine Suchmaschine. Antworte nur mit der Suchanfrage: höchstens acht Wörter, "
                      "auf Deutsch, ohne Anführungszeichen, ohne Erklärung. Geht aus dem Gespräch nicht hervor, was gesucht werden soll, antworte nur mit: NICHTS"}] + verlauf + \
                    [{"role": "user", "content": (f"[Zuletzt gesucht: {alt}]\n" if frisch else "") + f"Der Mensch sagt jetzt: „{text}“\n"
                      "[Aufgabe: Schreib die Suchanfrage, die findet, was der Mensch wissen will. Tippfehler korrigieren.]"}]
                with _fern_anfrage(fg, {"messages": n, "temperature": 0.2, "max_tokens": 60, "stream": False,
                                        "chat_template_kwargs": {"enable_thinking": False}}, 4) as r_:
                    je = json.loads(r_.read().decode())
                neu = re.sub(r"<think>.*?</think>", "", je["choices"][0]["message"].get("content") or "", flags=re.S).strip().strip("„“\"'").splitlines()
                neu = " ".join((neu[0] if neu else "").split())[:120]
                if neu and "NICHTS" not in neu.upper() and 2 <= len(neu.split()) <= 12 and not such_duenn(neu):
                    print(f"  Suche: Folgefrage ohne eigenen Inhalt, Anfrage aus dem Gespräch: {neu!r}  (statt {q!r})"); return neu
            except Exception as e:
                print(f"  (Suchanfrage aus dem Gespräch: großes Gehirn nicht da – {repr(e)[:80]})")
        if frisch:
            neu = " ".join([alt] + [w for w in neu_w if w.lower() not in alt.lower()])
            print(f"  Suche: Folgefrage ohne eigenen Inhalt, letzte Anfrage gilt weiter: {neu!r}  (statt {q!r})"); return neu
        print(f"  Suche: {q!r} hat keinen Inhalt und es gab keine Suche davor – ohne Suche weiter")
        return None

    def lage_fremd(self, sp):
        """Die Lage in einer weiteren Sprache (für SYSTEM_SPRACHE): Tag, Uhrzeit, wen er sieht."""
        kopf, mit, fremd, niemand = LAGE_SPRACHE[sp]
        g = SEHEN.SICHT["gesicht"] if SEHEN else None
        p = SEHEN.SICHT.get("person") if SEHEN else None
        if p in (None, "?"): p = self.kennt_wohl()
        if p and p != "?": sicht = mit.format(p=p)
        elif g and time.time() - g["t"] < 3: sicht = fremd
        else: sicht = niemand
        return kopf.format(tag=time.strftime("%A"), zeit=time.strftime("%H:%M")) + sicht

    def lage_vi(self):
        """Die Lage auf Vietnamesisch (für SYSTEM_VI). Deutsch: „Lage: Donnerstag, 14:30. Du siehst und sprichst mit X. /
        Du siehst einen Menschen, dessen Namen du nicht kennst. / Du siehst niemanden. Das Gesicht sieht … aus.
        Gegenstände, die du siehst: … Du bist fröhlich / etwas traurig.“"""
        tag = ("Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy", "Chủ nhật")[time.localtime().tm_wday]
        g = SEHEN.SICHT["gesicht"] if SEHEN else None
        p = SEHEN.SICHT.get("person") if SEHEN else None
        if not (g and time.time() - g["t"] < 3): sicht = "Bạn không nhìn thấy ai."
        elif p and p != "?": sicht = f"Bạn đang nhìn thấy và nói chuyện với {p}."
        else: sicht = "Bạn đang nhìn thấy một người mà bạn chưa biết tên."
        if SEHEN and g and time.time() - g["t"] < 3 and SEHEN.SICHT.get("ausdruck"):
            import dinge
            sicht += f" Khuôn mặt người đó trông {dinge.AUSDRUECKE_VI.get(SEHEN.SICHT['ausdruck'], 'bình thường')}."
        if SEHEN and time.time() - SEHEN.SICHT.get("dinge_t", 0) < 6 and re.search(r"thấy|nhìn|cái gì|gì đây|gì vậy", getattr(self, "letzter_text", ""), re.I):
            import dinge
            ds = dinge.satz(SEHEN.SICHT.get("dinge") or [], sprache="vi")
            sicht += f" Đồ vật bạn đang thấy: {ds}." if ds else " Bạn không thấy đồ vật nào mà bạn biết."
        laune = "Bạn đang rất vui." if self.laune > 0.75 else "Bạn hơi buồn." if self.laune < 0.35 else "Bạn đang vui."
        return f"Tình huống: {tag}, {time.strftime('%H:%M')}. {sicht} {laune}"

    def antworten(self, text, intern=False, auftakt=None, geste=None, t_ende=None, selbst_korrektur=None):
        """Hören → Qwen3 (gestreamt) → Stimme Satz für Satz. intern=True: Momo spricht von sich aus (Anstoß im Text).
        auftakt/geste: Ausdruck und Antennen-Geste, die mit dem ersten Ton starten (sonst wählt Qwen3 den Ausdruck).
        t_ende: Zeitpunkt, an dem der Mensch aufgehört hat zu sprechen (für „Antwortbeginn ≤ 3 s“, Briefing M2).
        selbst_korrektur: Momo korrigiert sich von selbst (selbst_nachpruefen); entfällt, wenn inzwischen jemand weitergeredet hat."""
        if intern and getattr(self, "schmollt", False): return None      # schmollt: von sich aus sagt er nichts (Begrüßung, Einfälle)
        with self.denkt:
            if selbst_korrektur is not None and getattr(self, "selbst_letzte", None) is not selbst_korrektur:
                print("  Selbstprüfung: Korrektur entfällt, das Gespräch ging inzwischen weiter"); return None
            t0 = time.monotonic()
            self.aktiv, self.t_ton = t0, None
            self.rede_ausdruck, self.rede_geste, self.in_antwort = auftakt, geste, True
            self.rede_gestik = None                    # vorgemerkte Geste des Gehirns gilt nur für diese Antwort
            E("zustand", "denkt"); self.g.zeige("denkt", 200, immer=True)
            menschen = ", ".join(SEHEN.namen()) if SEHEN and not self.gast else ""
            if STIMMEN and not self.gast:
                menschen = ", ".join(sorted(set(filter(None, menschen.split(", "))) | {n for n, _ in STIMMEN._BEKANNT}))
            da = {SEHEN.SICHT.get("person")} if SEHEN else set()
            if self.stimme_person[0] and time.time() - self.stimme_person[2] < 60: da.add(self.stimme_person[0])
            # Wiki: nur die Einträge, die zur Frage und zu den Anwesenden passen (höchstens 5), in die Lage – nicht in den
            # Systemtext, der bleibt gleich und damit im Zwischenspeicher von llama-server.
            ueber = "" if intern else self.mem.text(da, frage=text)
            selbst_ = ""                                # eigene Werte: nach dem Gedächtnis angehängt, unabhängig davon, was es findet
            if not intern and NETZ_FRAGE.search(text):          # „Welche IP hast du?“, „In welchem WLAN bist du?“
                try:
                    import vital
                    ns = vital.netz_satz()
                    if ns: selbst_ += f" Dein Netz gerade: {ns}"
                except Exception: pass
            if not intern and SELBST_FRAGE.search(text):        # „Ist dir warm?“, „Wie voll ist dein Akku?“, „Welches Modell bist du?“
                selbst_ += " " + selbst_auskunft()
            gross = (not intern) and fern_gehirn() is not None and not self.gast
            if gross:                                    # großes Gehirn, großer Kontext: mehr aus dem Gedächtnis mitgeben
                mehr = self.mem.wiki.fuer_prompt(text, [p_ for p_ in da if p_ and p_ != "?"], nur_treffer=False, n=20)
                ueber = mehr or ueber
            ueber = "" if ueber.startswith("(") else " Aus deinem Gedächtnis (nur nutzen, wenn es passt): " + ueber
            if selbst_: ueber += " Über dich selbst, gerade gemessen (nenne die Werte, nach denen gefragt ist, ehrlich und kurz):" + selbst_
            sb_ = getattr(self, "blick_szene", None)      # was er eben beim Zuschauen gesehen hat, mit Stimmung, Gefühl und dem, was er dazu weiß
            if sb_ and not intern and time.time() - sb_["t"] < ZUSCHAU_GILT_S:
                ueber += zuschau_fuer_lage(sb_, None if self.gast else self.mem.wiki, [p_ for p_ in da if p_ and p_ != "?"], time.time())
            if not intern and getattr(self, "selbst_bild", None):      # ein Video oder Bild von ihm selbst ist zu sehen
                ueber += selbstbild.lage(self.selbst_bild, time.time(), bool(SEHEN and hasattr(SEHEN, "schirme") and SEHEN.schirme()))
            if getattr(self, "dran", None) and not intern: ueber += dran_fuer_lage(self.dran, time.monotonic())
            if getattr(self, "such_ergebnis", None) and not intern:      # Treffer der Internetsuche: daraus antworten
                tief = getattr(self, "recherche_tief", False)
                ueber = (" Du hast gerade im Internet gesucht" + (" und die besten Seiten gelesen" if tief else "") + ". Antworte nur aus diesen Treffern, "
                         + ("genau auf die Frage, mit den Angaben von den Seiten (Zeiten, Preise, Namen wörtlich übernehmen), in höchstens vier kurzen Sätzen" if tief else "in zwei bis drei kurzen Sätzen")
                         + ", und sag, von welcher Seite es stammt. Steht die Antwort nicht darin, sag das ehrlich und sag, was du stattdessen gefunden hast. Bewegt hast du dich dabei nicht: behaupte keine Bewegung (19.12.2026). "
                         + (GESUND_HINWEIS + " " if GESUND.search(text) else "") + self.such_ergebnis)
                self.such_ergebnis = None
            if getattr(self, "ueberblick_ergebnis", None) and not intern:   # „Was steht heute an?“: Angaben aus alltag.py und Wetterdienst
                ueber = (" Der Mensch will wissen, was heute ansteht. Antworte nur aus diesen Angaben, in höchstens vier kurzen Sätzen, das Wichtigste zuerst. "
                         "Erfinde nichts dazu. " + self.ueberblick_ergebnis)
                self.ueberblick_ergebnis = None
            grenze = (MAX_SAETZE_GROSS, MAX_WOERTER_GROSS) if gross else (MAX_SAETZE, MAX_WOERTER)
            if gross: ueber += HINWEIS_GROSS
            if not intern: self.kontakt_zaehlen(text)
            anlass = antwort_anlass(text) if gross else "kurz"
            FERN["token"] = ANLASS[anlass][2]                    # Token-Obergrenze dieses Abrufs (None = FERN_TOKEN)
            if anlass != "kurz":
                grenze = ANLASS[anlass][:2]; ueber += ANLASS[anlass][3]
                print(f"  Antwortlänge: {anlass} (bis {grenze[0]} Sätze, {grenze[1]} Wörter, {ANLASS[anlass][2]} Token)")
            # Großes Gehirn mit Werkzeugen (S-X2): nur wenn der Server sie annimmt und Momo auf einen Menschen antwortet
            fern_w = WERKZEUGE_FERN if gross and FERN_WERKZEUGE_AN and time.monotonic() >= FERN.get("ohne_werkzeug", 0.0) else None
            if fern_w and (musik is None or not wissen.SUCHE or self.alltag is None):
                fern_w = [w for w in fern_w if not ((w["function"]["name"] == "musik" and musik is None) or (w["function"]["name"] == "suchen" and not wissen.SUCHE)
                                                    or (w["function"]["name"] in ("erinnern", "liste", "nachricht", "ueberblick") and self.alltag is None))]
            if fern_w: ueber += HINWEIS_WERKZEUGE
            if self.stimme is not None and getattr(self.stimme, "ton_fehler", None):
                ueber += " Dein Lautsprecher gibt gerade keinen Ton aus (Störung am Tongerät). Fragt jemand danach, sag das ehrlich."
            elif self.nur_text():
                ueber += " Dein Stumm-Modus ist an: Du antwortest gerade nur als Text auf dem Bildschirm, ohne Ton (so eingestellt)."
            elif self.stimme is not None and getattr(self.stimme, "volumen", 1.0) < 1.0:
                ueber += " Du sprichst gerade absichtlich leiser als sonst (so gewünscht)."
            if getattr(self, "wetter_ergebnis", None) and not intern:    # Angaben vom Wetterdienst: daraus antworten
                ueber = (" Du hast gerade beim Deutschen Wetterdienst nachgesehen. Antworte nur aus diesen Angaben, genau auf die Frage (heute, morgen, "
                         "ein bestimmter Tag, Regen, Temperatur), in ein bis zwei kurzen Sätzen. Nenne den Ort. Erfinde nichts dazu. " + self.wetter_ergebnis)
                self.wetter_ergebnis = None
            # Nicht dieselben Wörter wie eben: die letzten Antworten stehen als Verbot im Hinweis
            eben_ = [v["content"] for v in self.verlauf[:-1] if v["role"] == "assistant" and isinstance(v.get("content"), str) and v["content"].strip()][-3:]
            eben_alle_ = [v["content"] for v in self.verlauf[:-1] if v["role"] == "assistant" and isinstance(v.get("content"), str) and v["content"].strip()][-WIEDERHOLUNG_ANTWORTEN:]
            eben_kerne = {satz_kern(x_) for a_ in eben_alle_ for x_ in in_saetze(a_)} - {""}
            if eben_ and not intern:
                ueber += (" Deine letzten Antworten waren: " + " | ".join("„" + x.strip()[:90] + "“" for x in eben_) +
                          ". Sag jetzt etwas mit anderen Wörtern und einem anderen Satzanfang; wiederhole keinen dieser Sätze und keine Wendung daraus.")
            # Selbstprüfung: Zeigt dieser Satz, dass die letzte Antwort danebenlag? Dann entscheidet Momo selbst, was er tut
            # (korrigieren mit dem großen Gehirn, nachfragen oder ehrlich zugeben). Kostet keine Zeit: feste Regeln, kein Modell.
            selbst_aktion = None
            if not intern and selbstpruefung:
                try:
                    letzte_sp = getattr(self, "selbst_letzte", None)
                    befund_sp = selbstpruefung.reaktion(letzte_sp, text, time.monotonic())
                    selbst_aktion = selbstpruefung.entscheiden(letzte_sp, befund_sp, gross)
                    if selbst_aktion:
                        ueber += selbstpruefung.hinweis(selbst_aktion, letzte_sp, befund_sp)
                        self.selbst_korrektur_von = letzte_sp["ursprung"]
                        self.selbst_zugegeben = selbst_aktion == "zugeben"
                        print(f"  Selbstprüfung: letzte Antwort lag wohl daneben ({befund_sp}, war {letzte_sp['quelle']}es Gehirn) → {selbst_aktion}", flush=True)
                        E("info", f"Selbstprüfung: „{letzte_sp['antwort'][:60]}“ lag wohl daneben ({befund_sp}) → {selbst_aktion}")
                        messen("selbstpruefung", weg="reaktion", befund=befund_sp, aktion=selbst_aktion, quelle=letzte_sp["quelle"], gross_da=gross)
                except Exception as e_: print("  Selbstprüfung:", repr(e_)[:120])
            if not intern and time.monotonic() - getattr(self, "stur_t", -1e9) < STUR_S:
                if ENTSCHULDIGUNG.search(text or ""): self.stur_t = -1e9; ueber += " Du warst eben stur, weil dich jemand geärgert hat. Jetzt hat er sich entschuldigt: nimm es locker an."
                else: ueber += " Du bist gerade stur, weil dich jemand absichtlich ärgert: kurz und trocken, du gibst nicht nach. Beginne wieder mit [stur], bis er aufhört oder sich entschuldigt."
            if not intern and SEHEN is not None and time.time() - (SEHEN.SICHT.get("boden") or {}).get("t", 0) < 10:   # Boden, Hindernisse, Ziele
                try:
                    import boden
                    ueber += boden.satz(SEHEN.SICHT["boden"])
                except Exception as e_: print("  Boden:", repr(e_)[:100])
            if not intern and koerpergefuehl is not None:       # was ist an, was ist aus
                try:
                    import rueckenmark_leitung as rl_
                    ueber += koerpergefuehl.zustand_text(self.hals, getattr(self.k, "arme", None), rl_.ZUSTAND, koerpergefuehl.werkstatt_laufend(),
                                                         ant=getattr(self.k, "ant", None))
                except Exception as e_: print("  Körperzustand:", repr(e_)[:100])
            if not intern and getattr(self, "kg", None) is not None:       # Gelenke werden gerade eingerichtet: Stellung und Bewegung
                try: ueber += self.kg.lage() + (self.af.lage() if getattr(self, "af", None) is not None else "")
                except Exception as e_: print("  Körpergefühl:", repr(e_)[:100])
            if not intern and getattr(self, "gs", None) is not None:       # gesteuert werden
                try: ueber += self.gs.lage(getattr(self, "gs_prozess", ""))
                except Exception as e_: print("  Gesteuert:", repr(e_)[:100])
            # Kosename „Momi“: gehört (hoer.name_glatt) oder getippt. Er weiß, dass er gemeint ist, sein Name bleibt Momo.
            if not intern and (KOSENAME_TEXT.search(text) or (not getattr(self, "letzte_konsole", False) and hoer.LETZTE.get("kosename"))):
                ueber += HINWEIS_KOSENAME
            gz_ = None if intern or getattr(self, "frage_zuletzt", False) else gruss_zeit(text)
            if gz_: ueber += HINWEIS_GRUSS.format(art=_GRUSS_NAME[gz_])      # sonst antwortet das Modell auf „Morgen.“ mit „Morgen.“
            gew = [] if self.gast else self.mem.wiki.gewohnheiten()
            if gew: ueber += " Deine Gewohnheiten (halte dich daran): " + " ".join(g_.rstrip(".") + "." for g_ in gew)
            system = SYSTEM.format(wissen="Dein Gedächtnis ist ein Wiki. Was zur Frage passt, steht jeweils in der Lage.", menschen=menschen or "(noch niemand)",
                                   grosshirn=TEXT_GROSSHIRN if wissen.LLMS else "", suche=TEXT_SUCHE if wissen.SUCHE else "",
                                   gast="Gerade ist der Gäste-Modus an: Du merkst dir nichts und sagst das, wenn jemand fragt." if self.gast else "")
            self.letzter_text = text
            eintrag = {"role": "user", "content": text}
            lp_ = getattr(self, "letzter_lp", None)
            if not intern and not getattr(self, "letzter_sicher", True): self.unsicher.add(id(eintrag))
            elif not intern and not getattr(self, "letzte_konsole", False) and lp_ is not None and lp_ < LERN_LOGPROB:
                self.unsicher.add(id(eintrag))                   # verstanden, aber nicht sicher genug zum Lernen
                print(f"  (Sicherheit {lp_:.2f} unter {LERN_LOGPROB}: aus diesem Satz wird nichts gelernt)")
            elif not intern and not self.gast and self.gespraechspartner and not self.sprecher_belegt():
                self.unsicher.add(id(eintrag))                   # wer das gesagt hat, ist nicht belegt: nichts daraus lernen
                print(f"  (Sprecher nicht belegt: aus diesem Satz wird nichts über {self.gespraechspartner} gelernt)")
            # dem Gehirn sagen, dass der Sprecher nicht sicher ist und Behauptungen über Namen nicht übernommen werden.
            if not intern and not self.gast and not getattr(self, "letzte_konsole", False) and mehrere_im_raum():
                ueber += HINWEIS_MEHRERE
            if not intern and umgang:                       # Umgangston: dieser Satz und, bei Bekannten, der typische Ton
                ton_ = umgang.stil(text)
                wer_ = self.gespraechspartner if (self.gespraechspartner and id(eintrag) not in self.unsicher) else None
                typ_ = None
                if wer_ and not self.gast and UMGANG:
                    try: UMGANG.merken(wer_, ton_); typ_ = UMGANG.typisch(wer_)
                    except Exception as e_: print("  Umgang:", repr(e_)[:80])
                if ton_ or typ_:
                    print(f"  Umgangston: {ton_ or 'neutral'}" + (f", {wer_} typisch {typ_}" if typ_ else ""), flush=True)
                ueber += umgang.hinweis(ton_, typ_, wer_)
            if not intern and PROFIL and not self.gast:     # Personenprofil: Gesagtes merken, Alter/Kind/er-sie ans Gehirn
                try:
                    wer_p = self.gespraechspartner if (self.gespraechspartner and id(eintrag) not in self.unsicher) else None
                    profil_merken(self, text, wer_p)
                    p_ = self.gespraechspartner if self.gespraechspartner not in (None, "?") else None
                    if p_: ueber += PROFIL.hinweis(p_, eigenheit=bool(wer_p))
                    menschen_, tiere_ = profil_namen(self)
                    for x_ in [x for x in menschen_ + tiere_ if x != p_ and re.search(rf"\b{re.escape(x)}\b", text, re.I)][:3]:
                        ueber += PROFIL.hinweis(x_, gegenueber=False)
                except Exception as e_: print("  Profil:", repr(e_)[:80])
            self.verlauf = (self.verlauf + [eintrag])[-verlauf_max():]
            # Systemtext bleibt gleich → llama-server rechnet ihn nicht jedes Mal neu (Zwischenspeicher); die Lage
            # (Uhrzeit, wen er sieht/hört, Stimmung) steht nur in der neuesten Nachricht.
            fuer_qwen = re.sub(r"\(([^()]{25,})\)", r"[Hinweis, nicht vorlesen: \1]", text).strip()
            if re.search(r"antenne|fühler", text, re.I) and re.search(r"häng|haeng|runter|unten|sinken|traurig", text, re.I):
                self.werkzeug("antennen", {"bewegung": "haengen"})          # auf Zuruf, ohne Werkzeug-Aufruf des Modells
            elif re.search(r"antenne|fühler", text, re.I) and re.search(r"aufstell|aufricht|\bhoch\b|nach oben|stell\w* .{0,20}auf", text, re.I):
                self.werkzeug("antennen", {"bewegung": "aufstellen"})
            elif re.search(r"wackel|beweg", text, re.I) and re.search(r"antenne|ohr|fühler", text, re.I):
                self.werkzeug("antennen", {"bewegung": "wackeln"})          # auf Zuruf, ohne Werkzeug-Aufruf des Modells
            n = [{"role": "system", "content": system}] + self.verlauf[:-1] + \
                [{"role": "user", "content": f"[{self.lage()}{ueber}]\n{fuer_qwen}"}]
            sp = "de" if intern else self.rede_sprache
            if not intern: n[-1]["content"] += deutsch_hinweis(text, sp) + unterbrochen_hinweis(self, time.monotonic())
            if self.stimme is not None: self.stimme.rede_sprache = sp if sp in SYSTEM_SPRACHE else "de"
            if sp in SYSTEM_SPRACHE:                                        # Englisch, Spanisch …: eigener Systemtext, eigene Lage
                # („wenn man in Englisch antwortet, weiß er von nichts“): die fremdsprachige Lage enthielt nur
                # Tag, Uhrzeit und wen er sieht. Jetzt kommt die volle deutsche Lage samt Gedächtnis dazu, als Notiz.
                n = [{"role": "system", "content": SYSTEM_SPRACHE[sp]}] + self.verlauf[:-1] + \
                    [{"role": "user", "content": f"[{self.lage_fremd(sp)}]\n[{NOTIZ_SPRACHE.get(sp, NOTIZ_SPRACHE['en'])} {self.lage()}{ueber}]\n{fuer_qwen}"}]
            if sp == "vi" and self.kann_vi():                               # Vietnamesisch: eigener Systemtext, eigene Lage
                n = [{"role": "system", "content": SYSTEM_VI}] + self.verlauf[:-1] + \
                    [{"role": "user", "content": f"[{self.lage_vi()}]" + (f"\n[{NOTIZ_SPRACHE['vi']}{ueber}]" if ueber else "") + f"\n{fuer_qwen}"}]
            if BILD["an"] and not intern and SCHAU.search(text):            # „Was ist das?“: das Gehirn schaut selbst hin
                # Bildschirm, Handy, Laptop, Leinwand, Foto: mit 448 Punkten Breite bleibt vom Inhalt nichts übrig (Tom
                # „auf einem Bildschirm oder Handy kann er Bilder nicht erkennen“). Dann das Bild doppelt so
                # fein ans Gehirn geben (kostet mehr Rechenzeit; MESSEN am Jetson).
                fein = re.search(r"bildschirm|monitor|handy|telefon|laptop|tablet|leinwand|fernseh|foto|display|video|film", text, re.I)
                url = kamerabild(BILD_FEIN if fein else None)
                if url:
                    gez_ = [] if self.gast else gezeigt_liste(self.mem.wiki)      # was man ihm schon gezeigt hat: daran soll er es wiedererkennen
                    kennt_ = (" Diese Dinge hat man dir früher gezeigt; siehst du eines davon eindeutig im Bild, nenne es bei diesem Namen: "
                              + "; ".join(f"{th} ({aus[:120]})" for th, aus in gez_) + ".") if gez_ else ""
                    blick_auf_ding()
                    n[-1]["content"] = mit_bild(n[-1]["content"] + "\n[Hinweis, nicht vorlesen: Das Bild zeigt, was deine Kamera gerade sieht. "
                                                "Beantworte die Frage aus dem Bild, kurz und konkret. Nenne nur, was eindeutig zu sehen ist; bist du unsicher, sag das." + kennt_
                                                + " " + EIGENE_TEILE + "]", url)
                    M("Bild verstehen (Frage zum Kamerabild)", "Qwen3-VL-4B", "Jetson")
                    BILD["letzter_blick"] = time.monotonic(); E("sieht", "schaut für die Antwort selbst hin (Kamerabild ans eigene Seh-Modell auf dem Jetson)")
                    self.bild_gefragt = url
            saetze = queue.Queue()
            sprecher = None
            if self.stimme and not self.nur_text():
                sprecher = threading.Thread(target=self.stimme.sprich, args=(saetze, self.spricht, self._auftakt), daemon=True)
            gesamt, puffer, aufrufe, erster = "", "", [], None
            gesprochen = {"saetze": 0, "woerter": 0, "voll": False, "text": []}

            def satz_raus(st):
                nonlocal erster
                for w, aus, _w2, _a2 in WERKZEUG_TEXT.findall(st or ""):
                    if w.lower() == "gesicht" and aus.lower() in AUSDRUECKE: self.werkzeug("gesicht", {"ausdruck": aus.lower()})
                laut = None
                if erster is None and gesprochen["saetze"] == 0: self.dynamik_setzen(sauber(st), auftakt or gefuehl(st))
                if erster is None and gesprochen["saetze"] == 0 and not intern and STUR.match(st or ""):
                    if time.monotonic() - getattr(self, "stur_t", -1e9) > STUR_S: print("  Zustand: stur (das Gehirn schaltet auf stur)", flush=True); E("zustand", "stur")
                    if time.monotonic() - getattr(self, "stur_t", -1e9) > STUR_S: self.stur_t = time.monotonic()   # Uhr nur beim Beginn: stur endet nach STUR_S (Gegenprüfung 16.12.)
                    self.gesicht_grund = ("veraergert", "dich jemand absichtlich ärgert und du deshalb stur bist", self.stur_t)
                    try: self.senden({"t": "gaze", "x": random.choice([-0.6, 0.6]), "y": -0.1})
                    except Exception: pass
                if erster is None and not auftakt:            # Gesicht passend zum ersten Satz, startet mit dem ersten Ton
                    self.werkzeug("gesicht", {"ausdruck": gefuehl(st)})
                    # Zum Gefühl gehört ein Laut (Hihi, Ooh, Huch …; momo_seele.md), höchstens alle LAUT_PAUSE Sekunden
                    if gefuehl(st) in LAUTE and time.monotonic() - self.laut_t > LAUT_PAUSE and not intern:
                        laut = LAUTE[gefuehl(st)]
                st = sauber(st)
                if not st: return
                if not intern and len(st.split()) >= 4 and fast_gleich(satz_kern(st), eben_kerne):
                    gesprochen["doppelt"] = gesprochen.get("doppelt", 0) + 1
                    print(f"  (wörtliche Wiederholung verworfen: {st})"); return
                if lauf_prahlerei(st) and not laufen_frei():
                    print(f"  (falsche Aussage übers Laufen verworfen: {st})"); return
                if not intern:                                # nie nachsprechen, was der Mensch gerade gesagt hat
                    neu_st = ohne_echo(st, text)
                    if neu_st != st:
                        gesprochen["echo"] = gesprochen.get("echo", 0) + 1
                        print(f"  (Echo verworfen: {st}" + (f" → {neu_st})" if neu_st else ")"))
                        st = neu_st
                    if not st: return
                # Das Modell kürzt Namen ab („Steffi“, „Steff“; im Container bei jeder Einstellung): auf den Namen der Anwesenden zurück
                for nm in da:
                    if nm and nm != "?" and len(nm) >= 5:
                        st = re.sub(r"\b%s\w{0,3}\b" % re.escape(nm[:4]), lambda m: nm if m.group(0) != nm and
                                    difflib.SequenceMatcher(None, m.group(0).lower(), nm.lower()).ratio() >= 0.7 else m.group(0), st)
                if self.n_antwort % 5 and not re.search(r"hei(ß|ss)|name|wer bin ich|kennst du mich", text, re.I):
                    for nm in da:                           # Anrede mit Namen nur in jeder fünften Antwort
                        if nm and nm != "?":
                            st = re.sub(r"^%s,\s+(\w)" % re.escape(nm), lambda m: m.group(1).upper(), st)
                            st = re.sub(r",\s+%s(?=[,.!?])" % re.escape(nm), "", st)
                # Nicht jede Antwort mit einer Frage beenden (im Container 6–8 von 8 Antworten, bei jeder Einstellung):
                # endete die vorige Antwort mit einer Frage, fällt eine angehängte Frage jetzt weg.
                # („er fragt trotzdem komische Sachen“): eine angehängte Frage gibt es höchstens in jeder
                # dritten Antwort.
                if st.rstrip().endswith("?") and gesprochen["saetze"] >= 1 and not intern \
                        and (getattr(self, "frage_zuletzt", False) or self.n_antwort % 3 != 0):
                    return
                if gesprochen["saetze"] >= grenze[0] or gesprochen["woerter"] + len(st.split()) > grenze[1]:
                    gesprochen["voll"] = True; return      # das kleine Modell hält sich nicht an „kurz“: hier ist Schluss
                if self.stimme is not None and getattr(self.stimme, "abgebrochen", False) and gesprochen["saetze"] and time.monotonic() - getattr(self, "unterbrochen_t", 0) < 30:
                    gesprochen["voll"] = True; return      # dazwischengerufen: der Rest der Antwort entfällt
                gesprochen["saetze"] += 1; gesprochen["woerter"] += len(st.split()); gesprochen["text"].append(st)
                if erster is None:
                    erster = time.monotonic() - t0; self.satz_t = time.monotonic()
                    E("zustand", "spricht")
                    if not intern: self.rede_kopf = kopf_geste(st)
                    if sprecher: sprecher.start()
                    if laut: self.laut_t = time.monotonic(); saetze.put(laut)
                saetze.put(st)

            ergebnisse, erledigt, muss = [], set(), [False]

            def ausfuehren(liste, alle=True):
                for k, c in enumerate(liste):
                    if k in erledigt: continue
                    if not alle and c["function"]["name"] in ("grosshirn", "suchen"): continue   # erst nach dem Strom
                    erledigt.add(k)
                    try: args = json.loads(c["function"].get("arguments") or "{}")
                    except json.JSONDecodeError: args = {}
                    if c["function"]["name"] in ("grosshirn", "suchen") and erster is None:   # Stille überbrücken
                        satz_raus(nachschau_satz("" if intern or sp != "de" else text, c["function"]["name"] == "suchen", list(da) + [self.gespraechspartner]))
                    try:
                        if c["function"]["name"] == "lautstaerke" and not laut_erlaubt(text):
                            erg = "Nicht geändert: Der Mensch hat nichts zur Lautstärke gesagt. Antworte auf seinen Satz und erwähne das nicht."
                        else: erg = self.werkzeug(c["function"]["name"], args if isinstance(args, dict) else {})
                    except Exception as e_: print("  Werkzeug:", repr(e_)[:160]); erg = "Das hat nicht geklappt."
                    if self._muss_sagen: muss[0], self._muss_sagen = True, False
                    print(f"  [{c['function']['name']} {args}]")
                    ergebnisse.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": erg})

            # Kein Werkzeug für Gesicht, Antennen, Kennenlernen: das kleine Modell schrieb Aufrufe als Text („(gesicht) freude
            # (…)“) und antwortete immer gleich. Gefühl kommt als [marke] im Text, Kennenlernen macht namen_fluss.
            werkzeuge = ([w for w in WERKZEUGE if w["function"]["name"] == "merken"] if GROSS else []) + \
                        ([WERKZEUG_GROSSHIRN] if wissen.LLMS else []) + ([WERKZEUG_SUCHE] if wissen.SUCHE and SUCHE_PER_WERKZEUG else [])
            werkzeuge = werkzeuge or None
            if FERN.get("kontext") and fern_gehirn() is not None and not any(isinstance(m_.get("content"), list) for m_ in n):
                n, stufe_ = prompt_einpassen(n, FERN["kontext"], fern_w)      # der Prompt muss in den Kontext des Servers passen
                if stufe_: print(f"  (Prompt fürs große Gehirn eingepasst, Stufe {stufe_} von 4: jetzt {prompt_zeichen(n, fern_w)} Zeichen, der Server fasst {FERN['kontext']} Token)")
            n_erst = n
            for runde in (1, 2):
                for art, x in chat_strom(n, werkzeuge=(werkzeuge if runde == 1 else None), fern_werkzeuge=(fern_w if runde == 1 else None)):
                    if art == "text":
                        if gesprochen["voll"]: break           # genug gesagt: Rest nicht mehr rechnen
                        gesamt += x; puffer += x
                        puffer = re.sub(r"<think>.*?</think>", "", puffer, flags=re.S)
                        while (m := re.search(r"[.!?](\s|$)", puffer)) and m.end() < len(puffer):
                            satz_raus(puffer[:m.end()]); puffer = puffer[m.end():]
                    elif runde == 1:
                        aufrufe = x; ausfuehren(x, alle=False)
                # Abgerissene Antwort (strom_abgebrochen): keinen halben Satz sprechen. War noch nichts gesagt, dieselbe Frage einmal ohne
                # Strom stellen und diese Antwort sprechen; war schon etwas gesagt, entfällt nur der angefangene Satz.
                if puffer.strip() and not gesprochen["voll"] and not aufrufe and FERN.get("zuletzt") and strom_abgebrochen(FERN.get("strom"), puffer):
                    halb = puffer.strip()
                    kontext_lernen(FERN.get("strom"))                 # belegt der Server seine Grenze, gilt sie für alle weiteren Abrufe
                    if gesprochen["saetze"] == 0:
                        neu_ = fern_ganz(prompt_einpassen(n, FERN.get("kontext"))[0])
                        print(f"  (Antwort riss mitten im Satz ab: „…{halb[-40:]}“; noch einmal gefragt: " + (f"„{neu_[:80]}“)" if neu_ else "nichts bekommen, der halbe Satz bleibt)"), flush=True)
                        if neu_:
                            gesamt, puffer = neu_, ""
                            for s_ in in_saetze(neu_):
                                if not gesprochen["voll"]: satz_raus(s_)
                    else:
                        print(f"  (Antwort riss mitten im Satz ab: der angefangene Satz „…{halb[-40:]}“ entfällt)", flush=True); puffer = ""
                if puffer.strip() and not gesprochen["voll"]: satz_raus(puffer)
                puffer = ""
                if runde == 1 and aufrufe: ausfuehren(aufrufe)
                wissen_kam = muss[0] or any(c["function"]["name"] in MUSS_SAGEN for c in aufrufe)
                if runde == 2 or not aufrufe or (sauber(gesamt) and not wissen_kam):
                    break                                 # Ergebnis von grosshirn/kennenlernen muss Qwen3 noch aussprechen
                if not intern and ergebnisse and any(c["function"]["name"] in ("grosshirn", "suchen") for c in aufrufe):     # beim Thema bleiben
                    ergebnisse[-1] = dict(ergebnisse[-1], content=str(ergebnisse[-1]["content"]) + f"\n[Hinweis, nicht vorlesen: Die Frage war: „{text[:300]}“. Dass du nachsiehst, "
                                          "hast du schon gesagt. Beantworte jetzt genau diese Frage, ohne neue Einleitung. Passt das Ergebnis nicht dazu, sag das kurz.]")
                n = n + [{"role": "assistant", "content": gesamt, "tool_calls": [dict(c, type="function") for c in aufrufe]}] + ergebnisse
            if not gesprochen["text"] and not gesprochen.get("echo") and not intern and isinstance(n_erst[-1].get("content"), str):
                print(f"  (Sprachmodell lieferte nichts Sprechbares; roh: „{(gesamt or '').strip()[:80]}“"
                      + (f", Werkzeuge: {', '.join(c['function']['name'] for c in aufrufe)}" if aufrufe else "") + " – zweiter Versuch)")
                n2 = n_erst[:-1] + [dict(n_erst[-1], content=n_erst[-1]["content"] + "\n[Hinweis, nicht vorlesen: Antworte jetzt in ein bis zwei kurzen "
                                                                                       "gesprochenen Sätzen, ohne Werkzeug und ohne Klammern."
                                         + (" Deine Antwort war Wort für Wort dieselbe wie eben. Sag jetzt etwas anderes, das auf den letzten Satz des Menschen eingeht."
                                            if gesprochen.get("doppelt") else "")
                                         + (" Das hast du dafür gerade nachgesehen: " + " | ".join(str(e_["content"])[:1500] for e_ in ergebnisse) if ergebnisse else "") + "]")]
                zweit = ""
                try:
                    for art, x in chat_strom(n2, werkzeuge=None, fern_werkzeuge=None):
                        if art == "text": zweit += x
                except Exception as e_:
                    print("  (zweiter Versuch:", repr(e_)[:100] + ")")
                for st_ in in_saetze(re.sub(r"<think>.*?</think>", "", zweit, flags=re.S))[:2]: satz_raus(st_)
                if gesprochen["text"]: gesamt = zweit
                else: print(f"  (auch der zweite Versuch gab nichts; roh: „{zweit.strip()[:80]}“)")
            antwort = antwort_text(gesprochen["text"], gesprochen.get("echo"), intern)
            if not gesprochen["text"] and antwort: satz_raus(antwort)
            if not antwort:
                print(f"  (eigener Anstoß ohne Antwort vom Sprachmodell: Momo sagt nichts; roh: „{(gesamt or '').strip()[:80]}“"
                      + (f", Werkzeuge: {', '.join(c['function']['name'] for c in aufrufe)}" if aufrufe else "") + ")")
                self.verlauf = [v for v in self.verlauf if v is not eintrag]
                saetze.put(None)
                if sprecher and sprecher.is_alive(): sprecher.join()
                self.in_antwort = False; E("zustand", "hört zu")
                return None
            gedacht = time.monotonic() - t0
            if antwort.rstrip()[-1:] not in ".!?…:\"“”'" and (gesamt or "").strip():      # mitten im Satz zu Ende: zeigen, was das Sprachmodell wirklich geliefert hat
                print(f"  (Antwort endet ohne Satzzeichen; roh vom Sprachmodell: „…{(gesamt or '').strip()[-80:]}“)", flush=True)
            kern = lambda t: re.sub(r"^[^.!?]{0,30}[.!?]\s*", "", t).strip().lower()   # ohne den kurzen Anfangssatz
            if kern(antwort):                              # gleiche Antwort schon da: alte raus (kleines Modell kopiert sich)
                self.verlauf = [v for v in self.verlauf if not (v["role"] == "assistant" and kern(v["content"]) == kern(antwort))]
            self.verlauf.append({"role": "assistant", "content": antwort})
            if FERN.get("zuletzt"):
                q_ = wissen.eigenes() or {}
                M("Denken (Antwort)", str(q_.get("MODELL", "?")), f"Server {FERN['zuletzt']}")
                hirn = f"{q_.get('MODELL', '?')} (Server {FERN['zuletzt']})"
            else:
                M("Denken (Antwort)", os.path.basename(GEHIRN.get("modell") or LLM).replace(".gguf", ""), "Jetson")
                hirn = f"{_lokal_name()} (Momo selbst)"
            if self.stimme: M("Sprechen (Text → Stimme)", "VieNeu" if getattr(self.stimme, "rede_sprache", "de") == "vi" else "Pocket TTS", "Jetson")
            self.frage_zuletzt = antwort.rstrip().endswith("?"); self.n_antwort += 1
            if not intern: self.nachfrage_offen = False; self.nachfragen_n = 0      # ein Satz wurde verstanden und beantwortet
            if not intern: self.schmoll_n = 0
            if intern and selbstpruefung and selbst_korrektur is None:
                self.selbst_letzte = None                  # eigener Anstoß (Begrüßung, Frage): ein „Nein“ darauf gilt nicht der Antwort davor
            elif intern and selbstpruefung:                # eigene Korrektur: zählt als korrigiert, auf ein „Nein“ danach rät er nicht noch einmal
                self.selbst_letzte = selbstpruefung.merken(selbst_korrektur["frage"], antwort, "gross" if FERN.get("zuletzt") else "klein",
                                                           time.monotonic(), korrektur_von=selbst_korrektur["ursprung"])
            if not intern and selbstpruefung and selbst_aktion and getattr(self, "selbst_zugegeben", False):
                self.selbst_letzte = None; self.selbst_korrektur_von = None    # ehrlich zugegeben: Schluss mit dieser Frage
            elif not intern and selbstpruefung:              # festhalten, womit er geantwortet hat (für die Selbstprüfung beim nächsten Satz)
                try:
                    fiel_aus = FERN_MODUS == "alles" and not FERN.get("zuletzt") and not hat_bild(n_erst) and \
                               bool(wissen.eigene() if hasattr(wissen, "eigene") else wissen.eigenes())
                    konsole_ = getattr(self, "letzte_konsole", False)
                    self.selbst_letzte = selbstpruefung.merken(
                        text, antwort, "gross" if FERN.get("zuletzt") else "klein", time.monotonic(),
                        lp=None if konsole_ else lp_, sicher=True if konsole_ else getattr(self, "letzter_sicher", True),
                        verworfen=gesprochen.get("doppelt", 0) + gesprochen.get("echo", 0), server_fiel_aus=fiel_aus,
                        korrektur_von=getattr(self, "selbst_korrektur_von", None) if selbst_aktion else None)
                    self.selbst_korrektur_von = None
                    # Nachprüfung nur, wenn der Server eben erst ausfiel (seit Langem weg: lohnt nicht) und keine andere läuft
                    if selbstpruefung.nachpruefen_noetig(self.selbst_letzte) and not getattr(self, "selbst_prueft", False) \
                            and time.monotonic() - (FERN.get("lokal_seit") or time.monotonic()) < 60:
                        self.selbst_prueft = True
                        threading.Thread(target=self.selbst_nachpruefen, args=(self.selbst_letzte,), daemon=True).start()
                except Exception as e_: print("  Selbstprüfung:", repr(e_)[:120])
            if intern:                                     # eigene Anlässe („eingeschaltet, alles geladen“, „vor dir steht …“)
                self.verlauf = [v for v in self.verlauf if v is not eintrag]   # nicht im Verlauf: das kleine Modell kopiert sie
            print(f"  Momo (erster Satz nach {erster or 0:.1f} s, fertig gedacht nach {time.monotonic() - t0:.1f} s"
                  f"{', großes Gehirn ' + str(FERN['zuletzt']) if FERN.get('zuletzt') else ''}): {antwort}")
            E("antwort", f"{antwort}   (erster Satz nach {erster or 0:.1f} s)")
            if not intern:
                E("ablauf", f"gedacht mit {hirn}" + (f" über {FERN['weg']}" if FERN.get("zuletzt") and FERN.get("weg") else "") + f": erster Satz nach {erster or 0:.1f} s, fertig nach {gedacht:.1f} s"
                  + (f", Antwort auf {SPRACH_NAME.get(sp, sp)}" if sp != "de" else "") + (f", Werkzeuge: {', '.join(c['function']['name'] for c in aufrufe)}" if aufrufe else ""))
            E("gehirn", hirn)                              # nach der Antwort: die Gespräche-Seite hängt es an die letzte Sprechblase
            saetze.put(None)
            if sprecher and sprecher.is_alive(): sprecher.join()
            self.in_antwort = False
            FERN.pop("wieder_da", None)
            m = {"intern": intern, "erster_satz_s": round(erster or -1, 2), "gedacht_s": round(gedacht, 2),
                 "prompt_token": ZEITEN.get("prompt_n"), "prompt_ms": round(ZEITEN.get("prompt_ms") or 0),
                 "token_je_s": round(ZEITEN.get("predicted_per_second") or 0, 1), **(self.stimme.zuletzt if self.stimme else {})}
            if t_ende and self.t_ton:
                m["antwortbeginn_s"] = round(self.t_ton - t_ende, 2)
                print(f"  Antwortbeginn {m['antwortbeginn_s']:.1f} s nach Sprechende (Ziel ≤ 3 s, Briefing M2), "
                      f"Prompt {m['prompt_token']} Token neu in {m['prompt_ms']} ms")
                E("info", f"Antwortbeginn {m['antwortbeginn_s']:.1f} s (Ziel ≤ 3 s)")
            messen("antwort", **m)
            E("zustand", "hört zu")
            if not sprecher or not sprecher.is_alive():
                if not self.stimme and self.rede_ausdruck: self.g.zeige(self.rede_ausdruck, immer=True)
                elif not any(c["function"]["name"] == "gesicht" for c in aufrufe) and not auftakt:
                    self.g.zeige("neugierig", immer=True)
            self.letzte = self.aktiv = time.monotonic()
            if not intern: self.letzte_mensch = self.letzte       # ein Mensch hat etwas gesagt oder geschrieben
            self.ungefragt = self.ungefragt + 1 if intern else 0
            if intern and self.ungefragt >= 3: self.laune = max(0.0, self.laune - 0.1)    # ignoriert
            return antwort

    def eigenlaerm(self):
        """Macht Momo gerade selbst Lärm? Servos unter Strom (Arme, Hals), Kopf bewegt, Beine stehen/laufen, Lüfter hoch."""
        try:
            arme_ = getattr(self.k, "arme", None)
            if arme_ is not None and getattr(arme_, "an", False): return True
            if self.hals is not None and (getattr(self.hals, "an", False) or self.hals.bewegt()): return True
            import rueckenmark_leitung as rl_
            z = rl_.ZUSTAND
            if z and time.monotonic() - z.get("_t", -1e9) < 3 and z.get("mode") in ("stand", "walk", "sit"): return True
            l_ = luefter_stufe()
            return l_.isdigit() and int(l_) >= EIGENLAERM_LUEFTER
        except Exception:
            return False

    def koerper_takt(self):
        """Gelenk-Assistent offen: Momo spürt, welches Gelenk sich wohin bewegt (Protokoll, Live-Ansicht, Lage fürs Gespräch). Beim ersten
        bewegten Gelenk eines Bereichs sagt er einmal etwas dazu, wenn ein Mensch da ist. Er bewegt dabei selbst nichts."""
        if koerpergefuehl is None: return
        if getattr(self, "kg", None) is None: self.kg, self.kg_gesagt = koerpergefuehl.Koerpergefuehl(), set()
        for ev in self.kg.takt(koerpergefuehl.werkstatt_laufend()):
            if ev[0] == "start":
                print(f"  Körpergefühl: Gelenke werden eingerichtet ({koerpergefuehl.BEREICH_NAME.get(ev[1], ev[1])})", flush=True)
                E("info", f"Körpergefühl: {koerpergefuehl.BEREICH_NAME.get(ev[1], ev[1])} werden eingerichtet")
            elif ev[0] == "ende":
                print("  Körpergefühl: Einrichten beendet", flush=True); self.kg_gesagt.clear()
            elif ev[0] == "bewegt":
                satz_ = self.kg.satz(ev[1], ev[2]) + (" – fährt Momo selbst (Wackeln/Probefahrt)" if self.kg.von_selbst(ev[1]) else "")
                print(f"  Körpergefühl: {satz_}", flush=True); E("info", f"spürt: {satz_}")
                jetzt = time.monotonic()
                if self.kg.bereich not in self.kg_gesagt and not (self.spricht.is_set() or self.denkt.locked()) and jetzt > self.ruhe_bis \
                        and self.zustand != "schlaeft" and self.mensch_in_der_naehe() and not self.gast:
                    self.kg_gesagt.add(self.kg.bereich)
                    threading.Thread(target=self.sprechen, args=(self.kg.bemerkung(ev),),
                                     kwargs={"auftakt": "ueberrascht", "merken": False, "woertlich": True}, daemon=True).start()
        self.anfassen_takt()
        self.steuer_takt()

    def akku_takt(self):
        """Akku-Ansagen: Ladestand vom Rückenmark, bei 30 % „Mein Akku wird schwach“, bei 15 % „Ich muss gleich an
        die Steckdose“, je einmal, nicht beim Laden. Auch im Schlaf und mit Gästen: der Akku geht vor. Wartet, bis er nicht spricht oder
        denkt, damit keine Ansage verloren geht. Hier wird nichts gesendet und nichts gesperrt (Laufen sperrt das Rückenmark selbst)."""
        if akku_warnung is None: return
        if getattr(self, "akku_w", None) is None: self.akku_w = akku_warnung.AkkuWarnung()
        if self.spricht.is_set() or self.denkt.locked() or getattr(self, "geht_aus", False): return
        try:
            import rueckenmark_leitung
            a = rueckenmark_leitung.akku_aus_zustand()
        except Exception:
            a = None
        if not a or a.get("prozent") is None: return
        stufe = self.akku_w.takt(a["prozent"], bool(a.get("laedt")))
        if not stufe: return
        print(f"  Akku: {akku_warnung.info(stufe, a['prozent'])} ({a['volt']:.2f} V)", flush=True)
        E("info", akku_warnung.info(stufe, a["prozent"]))
        threading.Thread(target=self.sprechen, args=(akku_warnung.satz(stufe, a["prozent"]),),
                         kwargs={"merken": False, "woertlich": True}, daemon=True).start()

    def lauf_ansage_takt(self):
        """. Sagt, dass er scharf ist, dass Laufen wieder aus ist, warum
        er stehen bleibt oder welche Taste fehlt (laufsteuerung.py). Wörtlich, auch im Schlaf und mit Gästen: Es geht um Bewegung.
        Spricht er gerade, wartet die Ansage; nach einigen Sekunden verfällt sie."""
        if self.spricht.is_set() or self.denkt.locked() or getattr(self, "geht_aus", False) or self.ruhe_bis == float("inf"): return
        bw_ = sys.modules.get("bewegung_werkstatt")
        lauf = bw_._W[0].lauf if bw_ is not None and bw_._W else None
        a = lauf.ansage_holen() if lauf is not None else None
        if a is None: return
        print(f"  Laufen: Ansage ({a[0]})", flush=True); E("info", a[1])
        if getattr(self, "gs_gesagt", None): self.gs_gesagt = dict.fromkeys(self.gs_gesagt, time.monotonic())      # kein Spruch übers Steuern dazu
        threading.Thread(target=self.sprechen, args=(a[1],), kwargs={"merken": False, "woertlich": True}, daemon=True).start()

    def anfassen_takt(self):
        """Außerhalb des Gelenk-Assistenten: Kopf und Arme von Hand bewegt oder festgehalten, Sturz und
        Hochheben (Zustand des Rückenmarks). Momo sagt einen Spruch dazu; er bewegt dabei selbst nichts."""
        if getattr(self, "af", None) is None: self.af, self.af_gesagt, self.af_letzte = koerpergefuehl.Anfassen(), -1e9, []
        try:
            import rueckenmark_leitung
            z = rueckenmark_leitung.ZUSTAND
        except Exception:
            z = None
        jetzt = time.monotonic()
        frei = not (self.spricht.is_set() or self.denkt.locked()) and jetzt > self.ruhe_bis and self.zustand != "schlaeft" and not self.gast
        for ev in self.af.takt([("hals", self.hals), ("arme", getattr(self.k, "arme", None))], z):
            satz_, auftakt_, frei_ = None, "ueberrascht", None
            if ev[0] == "angefasst":
                was_ = (f"{koerpergefuehl._name(ev[1])}: {koerpergefuehl._richtung(ev[1], ev[2])}" if ev[3] == "hand" else
                        f"{koerpergefuehl._name(ev[1])} hängt beim Laufen fest" if ev[3] == "haengt" else f"{koerpergefuehl._name(ev[1])} wird festgehalten")
                print(f"  Körpergefühl: angefasst – {was_}", flush=True); E("info", f"spürt: {was_}")
                if ev[3] != "haengt" and jetzt - self.af_gesagt > 600 and self.mensch_in_der_naehe():   # festhängen: nur in der Lage
                    g_ = koerpergefuehl._name(ev[1]).split(" ")[0]
                    satz_ = koerpergefuehl.spruch_waehlen(koerpergefuehl.S_ANGEFASST, self.af_letzte).format(g=g_); auftakt_ = "neugierig"
                    frei_ = koerpergefuehl.spruch_aufgabe("angefasst", self.af_letzte, g_)
            elif ev[0] == "gestuerzt":
                print("  Körpergefühl: umgefallen (Rückenmark meldet Sturz)", flush=True); E("info", "umgefallen")
                satz_ = koerpergefuehl.spruch_waehlen(koerpergefuehl.S_STURZ, self.af_letzte); frei_ = koerpergefuehl.spruch_aufgabe("sturz", self.af_letzte)
                self.gesicht_grund = ("ueberrascht", "du eben umgefallen bist", jetzt)
            elif ev[0] == "hochgehoben":
                print("  Körpergefühl: hochgehoben", flush=True); E("info", "hochgehoben")
                satz_, auftakt_ = koerpergefuehl.spruch_waehlen(koerpergefuehl.S_HOCH, self.af_letzte), "staunend"; frei_ = koerpergefuehl.spruch_aufgabe("hoch", self.af_letzte)
            else:
                print(f"  Körpergefühl: {'wieder aufgerichtet' if ev[0] == 'aufgerichtet' else 'wieder abgesetzt'}", flush=True)
            if satz_ and frei:
                if ev[0] == "angefasst": self.af_gesagt = jetzt
                frei = False
                # Ersatzsatz aus der Liste; ist das große Gehirn da, erfindet es einen neuen (eigene_worte mit frei)
                threading.Thread(target=self.sprechen, args=(satz_,), kwargs={"auftakt": auftakt_, "merken": False, "frei": frei_}, daemon=True).start()

    def steuer_takt(self):
        """Gesteuert werden: Momo merkt, wenn ihn jemand mit dem Controller steuert, entscheidet selbst, ob das
        gerade zu dem passt, was er tut, und sagt es, wenn es ihn stört. Nur lesen und reden: Not-Aus, Anhalten und stromlos laufen wie
        bisher, hier wird nichts gesendet und nichts gesperrt."""
        if koerpergefuehl is None or not hasattr(koerpergefuehl, "Gesteuert"): return
        if getattr(self, "gs", None) is None:
            self.gs, self.gs_gesagt, self.gs_letzte, self.gs_prozess = koerpergefuehl.Gesteuert(), {"stoert": -1e9, "hilft": -1e9}, [], ""
        st, nr, lauf = None, None, None
        c_ = sys.modules.get("controller")
        if c_ is not None:
            with c_._L: st = dict(c_.STAND); st["achsen"] = list(st.get("achsen") or [])
            nr = dict(getattr(c_, "ACHSEN_NR", {}) or {}) or None
        bw_ = sys.modules.get("bewegung_werkstatt")
        if bw_ is not None and getattr(bw_, "_W", None) and getattr(bw_._W[0], "lauf", None) is not None: lauf = bw_._W[0].lauf.art
        jetzt = time.monotonic()
        for ev in self.gs.takt(st, lauf, nr):
            if ev[0] == "ende":
                print(f"  Gesteuert: vorbei ({ev[1]} s)", flush=True); E("info", f"nicht mehr gesteuert ({ev[1]} s)"); continue
            gespr_ = jetzt - self.letzte_mensch < 30 or self.spricht.is_set() or self.denkt.locked()
            arme_ = getattr(self.k, "arme", None)
            geste_ = any(o is not None and hasattr(o, "ablauf_laeuft") and o.ablauf_laeuft() for o in (self.hals, arme_))
            if ev[0] == "start":
                self.gs_prozess = koerpergefuehl.prozess_text(gespr_, koerpergefuehl.werkstatt_laufend(), lauf, geste_)
                print(f"  Gesteuert: per Controller ({self.gs.was_text()}){'; dabei: ' + self.gs_prozess if self.gs_prozess else ''}", flush=True)
                E("info", f"wird gesteuert: {self.gs.was_text()}")
            else:
                print("  Gesteuert: hektisch", flush=True)
            art_ = koerpergefuehl.steuer_vorschlag(gespr_, geste_, self.gs.hektisch)
            if jetzt - self.gs_gesagt[art_] < (60 if art_ == "stoert" else 900): continue
            if self.spricht.is_set() or self.denkt.locked() or jetzt < self.ruhe_bis or self.zustand == "schlaeft" or self.gast: continue
            self.gs_gesagt[art_] = jetzt
            liste_ = koerpergefuehl.S_GESTEUERT_STOERT if art_ == "stoert" else koerpergefuehl.S_GESTEUERT_HILFT
            satz_ = koerpergefuehl.spruch_waehlen(liste_, self.gs_letzte)
            frei_ = koerpergefuehl.steuer_aufgabe(self.gs.was_text(), self.gs_prozess, self.gs_letzte, self.gs.hektisch)
            threading.Thread(target=self.sprechen, args=(satz_,), kwargs={"auftakt": "nachdenklich" if art_ == "stoert" else "neugierig",
                             "merken": False, "frei": frei_}, daemon=True).start()

    def selbst_nachpruefen(self, letzte):
        """Selbstprüfung im Hintergrund: Das kleine Modell hat eine Wissensfrage beantwortet, weil der Server zu langsam war. Momo
        fragt das große Gehirn (mit mehr Geduld), ob die Antwort stimmt. Liegt sie falsch und hat seitdem niemand weitergeredet,
        korrigiert er sich von selbst, einmal. Die Antwortzeit ändert das nicht: Momo hat da schon gesprochen."""
        try: self._selbst_nachpruefen(letzte)
        finally: self.selbst_prueft = False

    def _selbst_nachpruefen(self, letzte):
        t0 = time.monotonic()
        wege = wissen.eigene() if hasattr(wissen, "eigene") else ([wissen.eigenes()] if wissen.eigenes() else [])
        roh, fehler_ = "", ""
        for q in wege:
            try:
                with _fern_anfrage(q, {"messages": selbstpruefung.pruef_nachrichten(letzte), "temperature": 0.2, "max_tokens": 200,
                                       "stream": False, "chat_template_kwargs": {"enable_thinking": False}}, selbstpruefung.NACHPRUEF_TIMEOUT) as r:
                    je = json.loads(r.read().decode())
                roh = je["choices"][0]["message"].get("content") or ""
                if isinstance(roh, list): roh = " ".join(x.get("text", "") for x in roh if isinstance(x, dict))
                break
            except Exception as e: fehler_ = repr(e)[:80]
        falsch, richtig = selbstpruefung.pruef_ergebnis(roh)
        dauer = time.monotonic() - t0
        messen("selbstpruefung", weg="nachpruefung", ergebnis="falsch" if falsch else ("ok" if roh else "kein_server"), dauer_s=round(dauer, 1))
        if not roh:
            print(f"  Selbstprüfung: großes Gehirn für die Nachprüfung nicht erreichbar ({fehler_ or 'kein Server'})"); return
        if not falsch:
            print(f"  Selbstprüfung: großes Gehirn bestätigt die schnelle Antwort ({dauer:.1f} s)"); return
        E("info", f"Selbstprüfung: großes Gehirn sagt, „{letzte['antwort'][:60]}“ stimmt nicht")
        for _ in range(20):                            # spricht er noch oder denkt er, kurz warten (höchstens 5 s)
            if not (self.spricht.is_set() or self.denkt.locked()): break
            time.sleep(0.25)
        jetzt = time.monotonic()
        if getattr(self, "selbst_letzte", None) is not letzte or self.spricht.is_set() or self.denkt.locked() or mensch_spricht_gerade(jetzt) \
                or jetzt < self.ruhe_bis or jetzt - letzte["t"] > selbstpruefung.NACHPRUEF_S + 5:
            print(f"  Selbstprüfung: Korrektur entfällt (Gespräch ging weiter, er ist still oder es ist zu spät): {richtig}"); return
        print(f"  Selbstprüfung: korrigiert sich selbst ({dauer:.1f} s nach der Antwort): {richtig}", flush=True)
        messen("selbstpruefung", weg="nachpruefung", aktion="selbst_korrigiert")
        # Wächter in antworten: hat inzwischen jemand weitergeredet, entfällt die Korrektur; den neuen Stand setzt antworten selbst
        self.antworten(selbstpruefung.korrektur_anstoss(letzte, richtig), intern=True, auftakt="verlegen", selbst_korrektur=letzte)

    def begegnung(self, name):
        """Rückruf aus sehen.py, einmal je Begegnung: bekannte Person mit Namen begrüßen (höchstens alle 10 min),
        unbekannte Person fragen, wer sie ist. Ist Momo gerade beschäftigt, wartet er bis zu 20 s.
        Schläft er, wacht er zuerst auf; direkt nach dem Aufwachen begrüßt er auch, wenn die 10 min noch nicht um sind."""
        self.regt("gesicht")
        self.bereit.wait(180)                          # Wach-Meldung kommt zuerst
        for _ in range(40):
            if not (self.spricht.is_set() or self.denkt.locked()): break
            time.sleep(0.5)
        else:
            return
        if not SEHEN or not SEHEN.SICHT["gesicht"] or time.monotonic() < self.ruhe_bis: return     # auch bei laufendem Fernseher: ein Gesicht im Raum ist ein Mensch
        try:
            frisch = time.monotonic() - self.frisch_wach < 60
            wach = "Du bist gerade davon aufgewacht. " if frisch else ""
            if name:
                if getattr(self, "lektion", None): return      # mitten im Unterricht nicht neu begrüßen
                if not frisch and time.time() - self.gegruesst.get(name, 0) < 600: return
                if not hasattr(self, "gegruesst_davor"): self.gegruesst_davor = {}
                self.gegruesst_davor[name] = self.gegruesst.get(name)
                self.gegruesst[name] = time.time()
                self.laune = min(1.0, self.laune + 0.1)
                E("info", f"begrüßt {name}"); messen("begruessung", bekannt=True, nach_aufwachen=frisch)
                vorher = self.gegruesst_davor.get(name) if hasattr(self, "gegruesst_davor") else None
                t_gruss = self.an_mensch_t = time.monotonic()
                self.sprechen(gruss_satz(name, frisch), auftakt="freude", geste="Begrüßen",
                              frei=gruss_aufgabe(name, frisch, self.gruesse, time.time() - vorher if vorher else None))
                self.gruss_merken()
                self.gespraechspartner = name
                self.ruf_folge, self.ruf_nur = RUF_FOLGEN, True; self.ruf_t = time.monotonic()
                self.ausrichten(name)                            # hinterlassene Nachrichten, verpasste Erinnerungen
                try:
                    if self.routine_lauf(name): return           # Morgen- oder Abendroutine, wenn dieser Mensch sie will (einmal am Tag)
                except Exception as e: print("  Tagesroutine:", repr(e)[:120])
                try:
                    if self.gemeinsames(name): return            # einmal am Tag: etwas Gemeinsames, das stimmt (N-2)
                except Exception as e: print("  Vertrautheit:", repr(e)[:120])
                if HOER.get("satz_start", -1e9) > t_gruss - 1.0 or HOER.get("sprache_t", -1e9) > t_gruss:
                    print("  (nach der Begrüßung hat schon jemand gesprochen: kein Anknüpfen, Momo hört zu)"); return
                letzt = None if self.gast else self.mem.wiki.letztes_gespraech(name)
                # Anknüpfen an das letzte Gespräch (Soll S-X5): seit 13.11. aus, weil die freien Sätze des kleinen Modells danebenlagen.
                # Mit dem großen Gehirn wieder an (MOMO_ANKNUEPFEN=0 schaltet es ab); ohne Server bleibt es bei der Begrüßung.
                aufg_ = ankn_aufgabe(name, letzt) if letzt else None
                if (EIGEN_FREI or (ANKNUEPFEN and fern_gehirn() is not None)) and aufg_ and time.time() - self.angeknuepft.get(name, 0) > 3600:   # höchstens einmal je Stunde: da weitermachen, wo wir waren
                    self.angeknuepft[name] = time.time()
                    self.antworten(aufg_, intern=True)
            elif not self.gast:
                # Einmal fragen, nicht bei jedem Wiederfinden: das Gesicht geht beim Kopfdrehen oft kurz verloren

                jetzt = time.monotonic()
                if jetzt - self.unbekannt_gefragt < UNBEKANNT_PAUSE: return
                if self.kennt_wohl():                           # Stimme erkannt oder eben noch ein bekanntes Gesicht: nicht fragen
                    print(f"  (Gesicht unsicher, aber wohl {self.kennt_wohl()}: fragt nicht nach dem Namen)"); return
                if jetzt - self.letzte_mensch < IM_GESPRAECH:   # man redet schon miteinander: nicht dazwischenfragen
                    return
                self.unbekannt_gefragt = jetzt
                E("info", "unbekanntes Gesicht: fragt, wer das ist"); messen("begruessung", bekannt=False, nach_aufwachen=frisch)
                hand_ = False
                try:
                    import gestik_anschluss
                    hand_ = gestik_anschluss.hand_anbieten(self)          # reicht die Hand mit dem ersten Ton (nur im Stand, Arme an)
                except Exception as e: print("  Begegnung: Hand", repr(e)[:80])
                self.sprechen(wahl(S_WER_HAND if hand_ else S_WER), auftakt="neugierig", geste=None if hand_ else "Begrüßen")
        except Exception as e:
            print("  Begegnung:", e)

    def begegnung_weitere(self, name):
        """Neben dem Menschen, den Momo anschaut, ist noch ein bekannter da (sehen.py): einmal mit Namen grüßen. Der Gesprächspartner
        bleibt, wer er war; Nachrichten und Tagesroutine kommen erst, wenn Momo diesen Menschen selbst anschaut."""
        self.bereit.wait(180)
        for _ in range(40):
            if not (self.spricht.is_set() or self.denkt.locked()): break
            time.sleep(0.5)
        else: return
        if self.gast or getattr(self, "lektion", None) or self.zustand == "schlaeft" or time.monotonic() < self.ruhe_bis or time.time() - self.gegruesst.get(name, 0) < 600: return
        if not any(x["name"] == name for x in SEHEN.SICHT.get("leute") or []): return       # inzwischen weg
        vorher = self.gegruesst.get(name); self.gegruesst[name] = time.time()
        E("info", f"begrüßt außerdem {name}"); messen("begruessung", bekannt=True, weitere=True)
        self.sprechen(gruss_satz(name), auftakt="freude", frei=gruss_aufgabe(name, False, self.gruesse, time.time() - vorher if vorher else None))
        self.gruss_merken()

    def gruss_merken(self):
        """Den eben gesagten Gruß behalten, auch über einen Neustart: der nächste soll anders klingen."""
        self.gruesse = (self.gruesse + [getattr(self, "letzter_satz", "")])[-GRUSS_MERKEN:]
        if self.gast: return
        try:
            with open(GRUSS_DATEI + ".neu", "w", encoding="utf-8") as f: json.dump(self.gruesse, f, ensure_ascii=False)
            os.replace(GRUSS_DATEI + ".neu", GRUSS_DATEI)
        except OSError as e: print("  Grüße merken:", repr(e)[:80])

    def witz_erzaehlen(self, mensch="", t_ende=None, nochmal=False):
        """Einen Witz aus der Sammlung, wörtlich: erst die Frage, kurze Pause, dann die Pointe mit lachendem Gesicht.
        nochmal: den letzten noch einmal (jemand hat ihn nicht gehört). Wird die Frage abgebrochen (Dazwischenreden), kommt keine Pointe,
        und der Witz zählt nicht als erzählt."""
        if not hasattr(self, "witze_erzaehlt"): self.witze_erzaehlt = witze_laden()
        offen = getattr(self, "witz_offen", None)
        if nochmal and getattr(self, "witz_letzter", None) is not None: i = self.witz_letzter; vor = wahl(S_WITZ_NOCHMAL)
        elif offen is not None: i = offen; vor = wahl(S_WITZ_VOR)
        else:
            witz_waehlen(self.witze_erzaehlt); i = self.witze_erzaehlt.pop(); vor = wahl(S_WITZ_VOR)
        frage, pointe = WITZE[i]
        print(f"  Witz Nr. {i + 1} von {len(WITZE)} aus der Sammlung{' (nochmal)' if nochmal else ''}"); E("info", "erzählt einen Witz")
        self.sprechen(vor + " " + frage, auftakt="frech", mensch=mensch, t_ende=t_ende, woertlich=True)
        st = getattr(self, "stimme", None)
        if st is not None and getattr(st, "abgebrochen", False):
            self.witz_offen, self.witz_letzter, self.witz_t = i, i, time.monotonic()   # nicht zu Ende: zählt nicht; „nichts gehört“ → nochmal
            print(f"  Witz Nr. {i + 1}: Frage abgebrochen – keine Pointe, zählt nicht als erzählt", flush=True); return
        time.sleep(0.7)
        self.sprechen(pointe, auftakt="lachen", woertlich=True)
        self.witz_offen, self.witz_letzter = None, i
        if i not in self.witze_erzaehlt: self.witze_erzaehlt.append(i); witze_merken(self.witze_erzaehlt)
        self.witz_t = time.monotonic()

    def stimme_lernen_getippt(self, name):
        """Getippt in der Live-Ansicht: „lern die Stimme von <Name>“. Startet dasselbe Einlernen wie „Momo, lern meine Stimme“, aber
        ohne Kamera: wer angemeldet tippt, bürgt dafür, wer gleich spricht. Nur für Menschen, die Momo schon kennt. → True (erledigt)."""
        if self.gast or STIMMEN is None or not hasattr(STIMMEN, "einlernen") or getattr(STIMMEN, "GAST", False):
            self.sprechen(S_STIMME_GEHT_NICHT[0], auftakt="verlegen", woertlich=True); return True
        kennt = set(SEHEN.namen() if SEHEN and hasattr(SEHEN, "namen") else []) | {n for n, _ in getattr(STIMMEN, "_BEKANNT", [])}
        wer = next((n for n in sorted(kennt) if n.lower() == name.strip().lower()), None)
        if wer is None:
            print(f"  Stimme lernen (getippt): „{name}“ ist nicht bekannt, nichts geändert")
            self.sprechen(S_STIMME_FREMD[0].format(n=name.strip().title()), auftakt="neugierig", woertlich=True); return True
        self.dialog = {"art": "stimme_lernen", "name": wer, "v": [], "t": time.monotonic()}
        STIMMEN.LETZTER["v"] = None
        print(f"  Stimme lernen: {wer} (getippt in der Live-Ansicht, ohne Kamera), wartet auf {STIMMEN.EINLERN_SAETZE} Sätze"); E("merken", f"Stimme lernen: {wer} spricht {STIMMEN.EINLERN_SAETZE} Sätze (getippt)")
        self.sprechen(S_STIMME_LOS[0].format(n=wer), auftakt="freude", woertlich=True); return True

    # ---------------------------------------------------------------- Zustände: schläft / wach
    def regt(self, grund, ganz=True):
        """Etwas ist passiert. ganz (Gesicht, Berührung, Ansprache): wach und Ruhezeit von vorn. Halb (Bewegung,
        Geräusch): wacht auf und schläft nach HALBWACH wieder ein, wenn sonst nichts kommt. → True, wenn er geschlafen hat."""
        jetzt = time.monotonic()
        if getattr(self, "geht_aus", False): return False
        if self.tiefschlaf and grund != "ansprache": return False      # auf Zuruf eingeschlafen: nur „Momo“ weckt ihn
        self.tiefschlaf = False
        with self.zl:
            if ganz: self.aktiv, self.muede = jetzt, False; self.bew_geweckt = False     # es kam jemand: keine Fehlweckung
            else: self.aktiv = max(self.aktiv, jetzt - (SCHLAF_NACH - HALBWACH))
            if self.zustand != "schlaeft": return False
            self.zustand = "wach"
            if ganz: self.frisch_wach = jetzt
            else: self.geweckt_t = jetzt               # halb wach: der nächste undeutliche Satz bekommt eine Antwort (geweckt_nachfrage)
        print(f"Momo wacht auf ({grund}{'' if ganz else ', halb'})")
        E("zustand", f"wacht auf ({grund})"); messen("aufwachen", grund=grund, ganz=ganz)
        threading.Thread(target=self._aufwach_bild, args=(ganz, grund), daemon=True).start()
        return True

    def _aufwach_bild(self, ganz, grund=""):
        if ganz:                                       # Augen auf, Antennen ruckartig hoch, dann neugierig
            self.k.roh("ueberrascht", 150, immer=True)
            if self.ant: threading.Thread(target=self.ant.geste, args=("Erschrecken", True), daemon=True).start()
            time.sleep(0.9)
            if not self.in_antwort: self.k.roh("neugierig", immer=True)
        else:                                          # blinzelt, lauscht
            self.k.roh("muede", 300, immer=True); time.sleep(0.6)
            if not self.in_antwort: self.k.roh("zuhoeren", immer=True)
            # eine Antenne hoch: lauscht. Nicht, wenn ihn eine Stimme geweckt hat: der Servo sitzt neben dem Mikrofon und
            # würde in den Satz hineinsurren, den er gerade verstehen soll.
            if self.ant and grund != "geräusch": self.ant.haltung(25, 0, dauer=0.5, vorrang=True)

    def einschlafen(self):
        with self.zl:
            if self.zustand == "schlaeft" or self.denkt.locked() or self.spricht.is_set(): return
            self.zustand = "schlaeft"
            if getattr(self, "bew_geweckt", False):    # von Bewegung geweckt, und es kam niemand: Fehlweckung
                self.bew_geweckt = False
                jetzt_ = time.monotonic()
                self.bew_leer = [t for t in getattr(self, "bew_leer", []) if jetzt_ - t < BEW_FENSTER] + [jetzt_]
        self.ruf_folge = 0                             # wer ihn vor dem Schlaf gerufen hat, muss ihn danach wieder rufen
        self.partner_stimme = []
        print("Momo schläft ein"); E("zustand", "schläft"); messen("einschlafen")
        try:                                           # laufende Geste sanft beenden (Kopf und Arme in die Grundstellung)
            import gestik_anschluss
            gestik_anschluss.stopp()
        except Exception as e: print("  Gesten:", repr(e)[:80])
        if not self.muede:                             # beim Müdewerden schon gegähnt → nicht zweimal
            self.k.roh("muede", 400, immer=True)
            if self.ant: self.ant.geste("Gähnen", True)
            if self.zustand != "schlaeft": return      # beim Gähnen geweckt
        self.k.roh("schlafend", 800, immer=True)
        if self.ant: self.ant.geste("Einschlafen", True, zurueck=False)

    def _zeig_blick(self, ding):
        """Ein Blick mit dem eigenen Seh-Modell auf das, was jemand vor die Kamera hält. Das Bild bleibt auf dem Jetson (chat_json
        schickt Nachrichten mit Bild nie an einen Server). → {"zu_sehen": bool, "beschreibung": str} oder None."""
        url = kamerabild()                                  # das Gezeigte ist nah an der Kamera: die übliche Bildbreite reicht und rechnet schneller
        blick_auf_ding()                                    # erst nach dem Bild: der Kopf fährt, der zweite Blick (ZEIG_NOCHMAL_S) sieht es dann mittiger
        if not url: return None
        import contextlib
        with (contextlib.nullcontext() if fern_gehirn() else self.denkt), LOKAL:
            r = chat_json([{"role": "user", "content": mit_bild(ZEIG_FRAGE.format(ding=ding), url)}], ZEIG_SCHEMA, max_tokens=200)
        M("Bild verstehen (Gezeigtes ansehen)", "Qwen3-VL-4B", "Jetson")
        return r if isinstance(r, dict) else None

    def anderer_roboter(self, name):
        """Momo ist nicht der einzige Roboter: einmal als Wissen ablegen."""
        if self.gast or not name: return
        try: self.mem.wiki.lernen("Andere Roboter", f"Bei uns gibt es noch einen Roboter: {name}. Momo ist nicht der einzige Roboter im Haus.", art="wissen")
        except Exception as e: print("  Anderer Roboter:", repr(e)[:100])

    def geraeusch_richtigstellen(self, text, t_ende=None):
        """„Momo, vergiss das Geräusch Öfen“ und „Nein, das sind Autos“ (bis GERAEUSCH_KORREKTUR_S nach „Das klingt nach …“): Rückfrage,
        geändert wird erst nach einem Ja (dialog_antwort). → True, wenn der Satz damit beantwortet ist."""
        mv_ = GERAEUSCH_VERGISS.search(text)
        mu_ = GERAEUSCH_UMBENENNEN.search(buchstaben_zusammen(text))
        zl_ = (getattr(self, "geraeusch", None) or {}).get("zuletzt") or {}
        if not mv_ and not mu_ and not (zl_ and time.monotonic() - zl_.get("t", -1e9) < GERAEUSCH_KORREKTUR_S): return False
        try: import geraeusche
        except ImportError: return False
        if mu_ and not self.gast:                           # „Das Geräusch heißt Backofen“, „Benenn das Geräusch Öfen in Backofen um“
            alt_ = (mu_.group("alt") or mu_.group("alt2") or "").strip()
            neu_ = ding_kurz((mu_.group("n") or mu_.group("n2") or "").strip(" .!?"))
            bekannt_ = geraeusche.namen()
            key = next((b for b in bekannt_ if alt_ and (b.lower() == alt_.lower() or ding_kurz(b).lower() == ding_kurz(alt_).lower())), None)
            if key is None and time.monotonic() - zl_.get("t", -1e9) < GERAEUSCH_KORREKTUR_S * 7: key = zl_.get("name")
            if key and neu_ and key in bekannt_ and not geraeusche.kein_name(neu_) and neu_.lower() != key.lower():
                return self.geraeusch_umbenennen_fragen(key, neu_, text, t_ende)
        if mv_:
            n_ = (mv_.group("n") or "").strip(" .!?")
            n_ = re.sub(r"^(?:namens|mit dem namen)\s+", "", n_, flags=re.I)
            if not n_ and time.monotonic() - zl_.get("t", -1e9) < GERAEUSCH_KORREKTUR_S * 3: n_ = zl_.get("name") or ""
            bekannt_ = geraeusche.namen()
            if not n_:
                self.sprechen(S_GERAEUSCH_WELCHES[0].format(n=bekannt_[0] if bekannt_ else "Staubsauger"), mensch=text, t_ende=t_ende, woertlich=True); return True
            key = next((b for b in bekannt_ if b.lower() == n_.lower() or ding_kurz(b).lower() == ding_kurz(n_).lower()), None)
            if key is None:
                print(f"  Geräusch vergessen: „{n_}“ ist nicht gespeichert (bekannt: {', '.join(bekannt_) or 'keins'})", flush=True)
                self.sprechen(S_GERAEUSCH_UNBEKANNT[0].format(n=n_), mensch=text, t_ende=t_ende, woertlich=True); return True
            self.dialog = {"art": "geraeusch_vergessen", "name": key, "t": time.monotonic()}
            print(f"  Geräusch vergessen: Rückfrage für „{key}“", flush=True)
            self.sprechen(S_GERAEUSCH_VERGESSEN_FRAGE[0].format(n=key), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
        if zl_ and time.monotonic() - zl_.get("t", -1e9) < GERAEUSCH_KORREKTUR_S and not self.gast:
            neu_ = geraeusch_korrektur(text, zl_["name"])
            if not neu_:                      # „… das ist kein Ofen, das ist ein Akkuschrauber“ kurz nach „Das klingt nach Öfen“ gilt dem Geräusch,
                mk_ = KEIN_DING.search(text)
                if mk_: neu_ = mk_.group("neu")
            if neu_ and ding_kurz(neu_).lower() != ding_kurz(zl_["name"]).lower() and name_aehnlich(neu_, zl_["name"]) \
                    and zl_["name"] in geraeusche.namen():         # nur anders geschrieben/verhört („Öfen“ → „Ofen“): umbenennen
                return self.geraeusch_umbenennen_fragen(zl_["name"], ding_kurz(neu_), text, t_ende)
            if neu_ and ding_kurz(neu_).lower() != ding_kurz(zl_["name"]).lower():
                bild_ = zl_.get("bild")
                ohr_ = getattr(self, "geraeusch_ohr", None)
                if bild_ is None and ohr_ is not None: bild_ = ohr_.klangbild()
                if bild_ is None: return False
                self.dialog = {"art": "geraeusch_umlernen", "name": neu_, "alt": zl_["name"], "bild": bild_, "t": time.monotonic()}
                print(f"  Geräusch: „{zl_['name']}“ soll {ding_kurz(neu_)} sein – Rückfrage", flush=True)
                self.sprechen(S_GERAEUSCH_UMLERNEN[0].format(n=ding_kurz(neu_)), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
        return False

    def geraeusch_umbenennen_fragen(self, alt, neu, text, t_ende=None):
        self.dialog = {"art": "geraeusch_umbenennen", "alt": alt, "name": neu, "t": time.monotonic()}
        print(f"  Geräusch umbenennen: „{alt}“ → „{neu}“ – Rückfrage", flush=True)
        self.sprechen(S_GERAEUSCH_UMBENENNEN_FRAGE[0].format(alt=alt, n=neu), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def geraeusch_lernen(self, wie_gesagt, bild, text=None, t_ende=None, art=None):
        """Das laufende Geräusch unter dem Namen merken, den der Mensch gesagt hat („unser Staubsaugroboter“, „Klinsmann“ mit art „der
        Staubsauger“)."""
        name = ding_kurz(wie_gesagt)
        if self.gast: self.sprechen("Im Gäste-Modus merke ich mir nichts.", mensch=text, t_ende=t_ende, woertlich=True); return
        if not name or bild is None: self.sprechen(S_GERAEUSCH_KEINS[0], mensch=text, t_ende=t_ende, woertlich=True); return
        import geraeusche
        n = geraeusche.lernen(name, bild)
        robot = bool(ROBOTER_NAME.search(name) or ROBOTER_NAME.search(art or ""))
        art_ = " ".join((art or "").split()).strip(" .,!?")
        if art_ and not re.match(_BEGLEITER + r"\s", art_, re.I): art_ = "der " + art_[:1].upper() + art_[1:]
        print(f"  Geräusch gelernt: {name}{' (' + art_ + ')' if art_ else ''} ({n} Klangbild(er) gespeichert)", flush=True); E("merken", f"Geräusch gelernt: {name}")
        self.geraeusch["gesagt"][name] = time.monotonic(); self.geraeusch["name"], self.geraeusch["name_t"] = name, time.monotonic()
        if robot: self.anderer_roboter(f"{name}, {art_}" if art_ else name)
        self.sprechen(f"Okay, so klingt also {wie_gesagt.strip(' .!?')}{', ' + art_ if art_ else ''}. Das merke ich mir." + (" Dann bin ich hier ja nicht der einzige Roboter!" if robot else ""),
                      auftakt="aufgeregt" if robot else "lernt", mensch=text, t_ende=t_ende, woertlich=True)

    def ding_richtig(self, alt, neu, text, t_ende=None):
        """„Das ist keine Kaffeemaschine, das ist unser Staubsaugroboter“: den falschen Gegenstand zurücknehmen, den Erkenner umbenennen,
        hinsehen und das Aussehen unter dem richtigen Namen merken. → True (beantwortet)."""
        alt_k, neu_k = ding_kurz(alt), ding_kurz(neu)
        if not alt_k or not neu_k or alt_k.lower() == neu_k.lower(): return False
        if not self.gast:                   # eine falsche Umbenennung zurücknehmen („Das ist kein Akkuschrauber, das ist ein Ofen“)
            try:
                import dinge
                k_ = dinge.alias_zuruecknehmen(alt_k, neu_k)
            except Exception: k_ = None
            if k_:
                print(f"  Richtigstellung zurückgenommen: der Erkenner nennt „{k_}“ wieder so (statt „{alt_k}“)", flush=True)
                E("merken", f"Richtigstellung zurückgenommen: {alt_k} → {neu_k}")
                self.sprechen(f"Alles klar, dann ist das wieder {neu.strip(' .!?')}.", auftakt="lernt", mensch=text, t_ende=t_ende, woertlich=True)
                return True
        # Nur, wenn es um etwas geht, das Momo gesehen hat: ein gemerkter Gegenstand, eine Klasse des Erkenners oder ein Blick von eben.
        # Sonst ist „Das ist kein Problem, das ist der Plan“ ein gewöhnlicher Satz.
        try:
            import dinge
            kennt = self.mem.wiki.ding_bekannt(alt_k) or dinge.klasse_bekannt(alt_k)
        except Exception: kennt = False
        if not kennt and time.monotonic() - BILD.get("letzter_blick", -1e9) > ZEIG_FOLGE_S: return False
        n_weg, umbenannt = 0, False
        if not self.gast:
            try: n_weg = self.mem.wiki.ding_verwerfen(alt_k)
            except Exception as e: print("  Richtigstellen:", repr(e)[:100])
            try:
                import dinge
                umbenannt = dinge.alias_setzen(alt_k, neu.strip(" .!?"))
            except Exception as e: print("  Richtigstellen (Erkenner):", repr(e)[:100])
        print(f"  Richtiggestellt: „{alt_k}“ ist {neu.strip(' .!?')} ({n_weg} Eintrag/Einträge zurückgenommen" + (", der Erkenner nennt es ab jetzt so" if umbenannt else "") + ")", flush=True)
        E("merken", f"Richtiggestellt: {alt_k} → {neu_k}")
        if ROBOTER_NAME.search(neu_k): self.anderer_roboter(neu_k)
        try:
            if BILD["da"] and self.zeigen(text, "zeig", neu.strip(" .!?"), t_ende): return True      # hinsehen, Aussehen merken, selbst antworten
        except Exception as e: print("  Richtigstellen (Hinsehen):", repr(e)[:100])
        self.sprechen(f"Alles klar: Das ist {neu.strip(' .!?')}. Das merke ich mir." + (" Dann bin ich hier ja nicht der einzige Roboter!" if ROBOTER_NAME.search(neu_k) else ""),
                      auftakt="lernt", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def mensch_in_der_naehe(self, grenze=60.0):
        """Ist ein Mensch da, dem Momo von sich aus etwas sagen kann (mensch_da)? Aus Kamera, letzter Antwort an einen Menschen und
        Stimmerkennung. Gilt für die Geräusch-Frage, „Das klingt nach …“, den anderen Roboter, „Ich seh nichts mehr“ und „Mir wird warm“."""
        g_ = SEHEN.SICHT.get("gesicht") if SEHEN else None
        sp_ = getattr(self, "stimme_person", (None, 0.0, 0.0))
        return mensch_da(time.time() - g_["t"] if g_ else 1e9, time.monotonic() - getattr(self, "letzte_mensch", -1e9), time.time() - sp_[2] if sp_[0] else 1e9,
                         bool(SEHEN and hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft()), grenze)

    def geraeusch_faden(self):
        """Eigener Faden: Geräusche wiedererkennen und nach unbekannten fragen (geraeusch_takt); den anderen Roboter grüßen, wenn der
        Erkenner ihn im Bild meldet. Momos eigene Stimme und seine Musik zählen nicht."""
        try:
            import geraeusche, dinge
            self.geraeusch_ohr = geraeusche.Ohr(); hoer.GERAEUSCH = self.geraeusch_ohr
            alle_ = geraeusche.namen(); bekannt = [n for n in alle_ if not geraeusche.kein_name(n)]; kein_ = [n for n in alle_ if geraeusche.kein_name(n)]
            print("  Geräusche: " + (f"kenne {len(bekannt)}: {', '.join(bekannt)}" if bekannt else "kenne noch keins; bei einem gleichmäßigen Geräusch frage ich einmal, was es ist")
                  + (f" (übergangen, weil kein Name: {', '.join(kein_)} – Einträge bleiben in geraeusche.json)" if kein_ else ""), flush=True)
        except Exception as e:
            print("  Geräusche: aus –", repr(e)[:100], flush=True); return
        time.sleep(30)
        while True:
            time.sleep(GERAEUSCH_TAKT_S)
            try:
                if not GERAEUSCHE_AN or self.zustand == "schlaeft": continue
                jetzt = time.monotonic()
                da = self.mensch_in_der_naehe()
                frei = not self.spricht.is_set() and not self.denkt.locked() and not self.dialog and jetzt > self.ruhe_bis and not self.bockig_seit \
                    and jetzt - self.letzte_mensch > 20.0
                sag = lambda saetze, n_, aus_: threading.Thread(target=self.sprechen, args=(wahl(saetze).format(n=n_),), kwargs={"auftakt": aus_, "merken": False, "woertlich": True}, daemon=True).start()
                if not self.musik_an() and not self.spricht.is_set():
                    bild = self.geraeusch_ohr.klangbild()
                    name, wert = geraeusche.erkennen(bild) if bild is not None else (None, 0.0)
                    frei_ = frei and not kulisse(self) and geraeusch_frage_darf(self, jetzt)
                    for schritt in geraeusch_takt(self.geraeusch, name, self.geraeusch_ohr.dauer() if bild is not None else 0.0, jetzt, da, frei_):
                        robot = len(schritt) > 1 and bool(ROBOTER_NAME.search(schritt[1]))
                        if schritt[0] == "erkannt":
                            print(f"  Geräusch erkannt: {name} (Ähnlichkeit {wert:.2f}, Grenze {geraeusche.GLEICH:.2f})", flush=True); E("hoert", f"Geräusch: {name}")
                            if frei: self.g.zeige("aufgeregt" if robot else "neugierig", immer=True)
                        elif schritt[0] == "sag" and geraeusch_wohl_sprache(self, jetzt):
                            print(f"  Geräusch „{schritt[1]}“: ein Mensch ist im Bild oder hat eben gesprochen – wohl leise Sprache, Momo sagt nichts dazu"
                                  + (f" (Sprach-Erkennung im Fenster höchstens {self.geraeusch_ohr.sprache_max():.2f})" if hasattr(self.geraeusch_ohr, "sprache_max") else ""), flush=True)
                        elif schritt[0] == "sag":
                            self.geraeusch["zuletzt"] = {"name": schritt[1], "bild": bild, "t": time.monotonic()}      # für „Nein, das sind Autos“
                            sag(S_ROBOTER_HOERT if robot else S_GERAEUSCH_HOERT, schritt[1], "freude" if robot else "neugierig")
                        elif schritt[0] == "frag" and not self.gast:
                            print(f"  Geräusch: unbekannt, läuft seit {self.geraeusch_ohr.dauer():.0f} s (ähnlichstes bekanntes {wert:.2f}) – Momo fragt", flush=True)
                            self.dialog = {"art": "geraeusch_name", "bild": bild, "t": time.monotonic()}
                            self.ruf_folge, self.ruf_nur = max(getattr(self, "ruf_folge", 0), 1), True; self.ruf_t = time.monotonic()      # die Antwort braucht kein „Momo“
                            threading.Thread(target=self.sprechen, args=(wahl(S_GERAEUSCH_FRAGE),), kwargs={"auftakt": "neugierig", "merken": False, "woertlich": True}, daemon=True).start()
                    if bild is not None and not name and not da and frei and geraeusch_frage_darf(self, jetzt) and not self.gast and self.geraeusch_ohr.dauer() >= GERAEUSCH_FRAG_AB_S \
                            and jetzt - max(self.geraeusch["gefragt_t"], self.geraeusch.get("wartet_t", -1e9)) > GERAEUSCH_FRAG_PAUSE_S:
                        self.geraeusch["wartet_t"] = jetzt     # die Frage bleibt offen: gefragt wird, sobald ein Mensch da ist und es noch läuft
                        print(f"  Geräusch: unbekannt, läuft seit {self.geraeusch_ohr.dauer():.0f} s, aber niemand ist da: Momo fragt erst, wenn jemand da ist", flush=True)
                if SEHEN and time.time() - SEHEN.SICHT.get("dinge_t", 0) < 6:
                    roboter = [dinge.nenne(d["name"]) for d in (SEHEN.SICHT.get("dinge") or []) if ROBOTER_NAME.search(dinge.nenne(d["name"]))]
                    if roboter and da and frei and jetzt - self.geraeusch["gesehen_t"] > GERAEUSCH_SAG_PAUSE_S:
                        self.geraeusch["gesehen_t"] = jetzt
                        print(f"  Sehen: anderer Roboter im Bild ({roboter[0]})", flush=True); E("sieht", f"anderer Roboter: {roboter[0]}")
                        self.g.zeige("aufgeregt", immer=True); sag(S_ROBOTER_SIEHT, ding_kurz(roboter[0]), "freude")
            except Exception as e:
                print("  Geräusche:", repr(e)[:140]); time.sleep(30)

    def tier_zeigen(self, text, t_ende=None):
        """„Das ist Coco, unser Papagei“: hinsehen, Art und Aussehen unter dem Namen merken. → True, wenn der Satz damit erledigt ist."""
        ts = tier_satz(text)
        if not ts or not (SEHEN and BILD["da"]): return False
        name, art = ts
        if not BILD["an"]:
            wechsel = threading.Thread(target=gehirn_wechseln, args=(LLM_BILD,), daemon=True); wechsel.start()
            self.sprechen(wahl(S_SCHAU), auftakt="neugierig", mensch=text, t_ende=t_ende)
            wechsel.join(60)
            if not BILD["an"]: return False
        BILD["bild_bis"] = time.monotonic() + BILD_HALTEN
        self.g.zeige("neugierig", immer=True)
        url, r = kamerabild(BILD_FEIN), None
        try:
            if url:
                import contextlib
                with (contextlib.nullcontext() if fern_gehirn() else self.denkt), LOKAL:
                    r = chat_json([{"role": "user", "content": mit_bild(TIER_FRAGE.format(name=name, art=art), url)}], TIER_SCHEMA, max_tokens=220)
                M("Bild verstehen (Tier ansehen)", "Qwen3-VL-4B", "Jetson")
        except Exception as e:
            print("  Tier: Blick nicht möglich:", repr(e)[:120])
        BILD["letzter_blick"] = time.monotonic()
        aus = " ".join(in_saetze(sauber(str((r or {}).get("beschreibung") or "")))[:2]).strip()
        if not (isinstance(r, dict) and r.get("zu_sehen") and aus):
            print(f"  Tier: „{name}“ ({art}) genannt, im Bild aber kein Tier erkannt"); E("sieht", f"sollte {name} ({art}) kennenlernen, sieht das Tier aber nicht")
            self.sprechen(f"{name}? Ich sehe das Tier noch nicht richtig. Zeig es mir bitte etwas näher.", auftakt="verwirrt", mensch=text, t_ende=t_ende, woertlich=True); return True
        genau = " ".join(str(r.get("art_genau") or "").split())[:40]
        was = art + (f" ({genau})" if genau and genau.lower() != art.lower() else "")
        if self.gast:
            self.sprechen(f"Hallo {name}! Im Gäste-Modus merke ich mir dich aber nicht.", auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True); return True
        wer = self.lern_person()
        eid = self.mem.wiki.lernen(name, f"{name} {TIER_MARKE} {was}" + (f", gehört zu {wer}" if wer else "") + f". {ZEIG_MARKE} {aus}", art="ding", von=wer or "", sicher=0.9)
        if eid: self.zuletzt_gelernt = [eid]
        print(f"  Tier kennengelernt: {name} ({was}): {aus}"); E("merken", f"Tier kennengelernt: {name} ({was})")
        self.tier_gruss = dict(getattr(self, "tier_gruss", {}), **{name: time.time()})
        self.erlebnis(f"hast du mir {name} vorgestellt", wer)
        self.sprechen(f"Hallo {name}! Dich merke ich mir. {aus}", auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True)
        self.tat = (f"Du hast eben das Tier {name} ({was}) kennengelernt und dir gemerkt, wie es aussieht", time.time())
        return True

    def dunkel_ansprechen(self):
        """Aus leben(): Steht jemand nah vor Momo, ist das Gesicht aber zu dunkel zum Erkennen (sehen.DUNKEL_GESICHT), fragt er freundlich
        nach – mit dem Namen dessen, mit dem er zuletzt (30 min) gesprochen hat. Höchstens alle DUNKEL_FRAGE_PAUSE; nicht, wenn er spricht,
        denkt, in Ruhe, im Unterricht, im Telefonat. → True, wenn gefragt."""
        if SEHEN is None or not hasattr(SEHEN, "SICHT"): return False
        if time.time() - SEHEN.SICHT.get("dunkel_gesicht_t", 0) > DUNKEL_FRAGE_S or SEHEN.SICHT.get("person") not in (None, "?"): return False
        if time.monotonic() < self.ruhe_bis or telefon_an(self) or getattr(self, "lektion", None) or self.dialog or self.spricht.is_set() \
                or self.denkt.locked() or getattr(self, "tiefschlaf", False): return False
        if time.monotonic() - getattr(self, "dunkel_gefragt_t", -1e9) < DUNKEL_FRAGE_PAUSE: return False
        self.dunkel_gefragt_t = time.monotonic()
        n = getattr(self, "gespraechspartner", None) if time.monotonic() - getattr(self, "letzte_mensch", -1e9) < 1800 else None
        print(f"  Gesicht zu dunkel zum Erkennen (Helligkeit {SEHEN.SICHT.get('dunkel_hell', 0):.0f}): Momo fragt nach" + (f" ({n}?)" if n else ""), flush=True)
        E("sieht", "Gesicht zu dunkel: fragt nach")
        self.sprechen(wahl(S_DUNKEL_NAME).format(n=n) if n else wahl(S_DUNKEL_GESICHT), auftakt="neugierig", woertlich=True)
        return True

    def filmen_reagieren(self):
        """Aus leben(): Wird Momo gefilmt (filmt_wohl), reagiert er einmal kurz darauf (posieren, winken, fragen) – höchstens alle
        FILMEN_PAUSE. Nicht, wenn er spricht oder denkt, in Ruhe, bei Fernseher, im Unterricht, im Tiefschlaf. → True, wenn reagiert."""
        if time.monotonic() < max(self.ruhe_bis, getattr(self, "medien_bis", 0.0)) or getattr(self, "lektion", None) or self.dialog \
                or self.spricht.is_set() or self.denkt.locked() or getattr(self, "tiefschlaf", False): return False
        if time.monotonic() - getattr(self, "gefilmt_t", -1e9) < FILMEN_PAUSE or not filmt_wohl(self): return False
        if getattr(self, "in_hoere", 0) or (hasattr(hoer, "spricht_jemand") and hoer.spricht_jemand(FILMEN_RUHE)): return False
        self.gefilmt_t = time.monotonic()
        wer = (SEHEN.SICHT.get("person") if SEHEN and hasattr(SEHEN, "SICHT") else None) or None
        wer = wer if wer and wer != "?" else getattr(self, "gespraechspartner", None) or "Jemand"
        print(f"  Handy auf Momo gerichtet ({wer}): wird wohl gefilmt, Momo reagiert", flush=True); E("sieht", f"{wer} filmt Momo wohl")
        threading.Thread(target=self.antworten, args=(f"({wer} hält gerade ein Handy auf dich – du wirst wahrscheinlich gefilmt oder fotografiert. "
                         f"Reagiere kurz und charmant darauf: zum Beispiel posieren, in die Kamera winken oder fragen, ob du jetzt berühmt wirst. Höchstens ein Satz.)",),
                         kwargs={"intern": True, "auftakt": "freude", "geste": "Begrüßen"}, daemon=True).start()     # eigener Faden: leben() läuft weiter
        return True

    def profil_takt(self):
        """Alle PROFIL_HANDY_TAKT s: hat ein erkannter Bekannter (Gesicht eben im Bild) das Handy in der Hand? Dann zählt der Tag für
        die Eigenheit „hat oft das Handy in der Hand“ (profil.py). Nie im Gäste-Modus, nie für Unbekannte."""
        if PROFIL is None or SEHEN is None or self.gast or not hasattr(SEHEN, "handy_gesehen"): return
        if time.monotonic() - getattr(self, "profil_handy_t", 0.0) < PROFIL_HANDY_TAKT: return
        self.profil_handy_t = time.monotonic()
        p_, g_ = SEHEN.SICHT.get("person"), SEHEN.SICHT.get("gesicht")
        if p_ not in (None, "?") and g_ and time.time() - g_["t"] < 5 and SEHEN.handy_gesehen(PROFIL_HANDY_TAKT):
            PROFIL.handy(p_)

    def tier_fragen(self):
        """Ein Tier ist zweimal hintereinander im Bild (Gegenstands-Suche), Momo kennt es nicht beim Namen: er fragt, wie es heißt.
        Nicht bei laufendem Fernseher, im Schlaf, in Ruhe, im Unterricht, im Telefonat oder im Gäste-Modus. → Art oder None."""
        if self.gast or not SEHEN or time.monotonic() < max(self.ruhe_bis, getattr(self, "medien_bis", 0.0)) or telefon_an(self) \
                or getattr(self, "lektion", None) or self.spricht.is_set() or self.denkt.locked() or getattr(self, "tiefschlaf", False): return None
        if hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft(): return None
        if time.time() - SEHEN.SICHT.get("dinge_t", 0) > 5: return None
        arten = [d["name"] for d in SEHEN.SICHT.get("dinge") or [] if re.search(r"\b(%s)\b" % TIERARTEN, str(d.get("name", "")), re.I)]
        nr = SEHEN.SICHT.get("dinge_nr", 0)
        vor = getattr(self, "tier_vor", (None, -9))
        if not arten: self.tier_vor = (None, nr); return None
        art = arten[0]
        if vor[1] == nr: return None                                   # dieselbe Suche schon gesehen
        self.tier_vor = (art, nr)
        if vor[0] != art or nr - vor[1] != 1: return None              # erst beim zweiten Mal hintereinander
        if getattr(self, "tier_gesehen", None): return None
        wort = art.split(" ", 1)[-1]
        try: schon = [e["thema"] for e in self.mem.wiki.alle() if e.get("art") == "ding" and f"{TIER_MARKE} {wort}".lower() in (e.get("text") or "").lower()]
        except Exception: schon = []
        if schon:                                                      # diese Art kennt er schon beim Namen: bei genau einem grüßen, sonst still
            if len(schon) == 1: self.tier_gesehen = (schon[0], time.time()); self.tier_gruessen()
            return None
        gefragt = getattr(self, "tier_gefragt", {})
        if time.time() - gefragt.get(art, 0) < TIER_FRAGE_PAUSE: return None
        self.tier_gefragt = dict(gefragt, **{art: time.time()})
        geschlecht = "f" if art.startswith("eine ") else "n" if wort in ("Pferd", "Schaf", "Kaninchen", "Meerschweinchen", "Huhn") else "m"
        self.tier_offen = (wort, time.time())
        print(f"  Tier im Bild ({art}), Momo kennt es nicht: fragt nach dem Namen"); E("sieht", f"{art}: fragt nach dem Namen")
        self.sprechen(wahl(S_TIER_FRAGE[geschlecht]).format(a=wort), auftakt="neugierig")
        return art

    def tier_antwort(self, text, t_ende=None):
        """Antwort auf „Wie heißt sie denn?“: „Minka.“, „Die heißt Minka.“, „Das ist Bello.“ → wie „Das ist Minka, unsere Katze“ (ansehen, merken)."""
        to = getattr(self, "tier_offen", None)
        if not to or time.time() - to[1] > TIER_ANTWORT_S: return False
        m = re.match(r"^\W*(?i:(?:sie|er|es|die|der|das|unser\w*|mein\w*)\s+(?:heißt|heisst|ist)\s+|das ist\s+|(?:die|der|das) da (?:ist|heißt)\s+)?([A-ZÄÖÜ][\wäöüß]{1,20})\W*$", text or "")
        if not m or m.group(1).lower() in KEIN_NAME: return False
        self.tier_offen = None
        name = m.group(1)
        print(f"  Tier: Antwort auf die Namensfrage: {name} ({to[0]})")
        if self.tier_zeigen(f"Das ist {name}, unser {to[0]}", t_ende): return True
        if self.gast: return False
        wer = self.lern_person()                                       # ohne Seh-Modell: den Namen trotzdem merken (Aussehen fehlt)
        self.mem.wiki.lernen(name, f"{name} {TIER_MARKE} {to[0]}" + (f", gehört zu {wer}" if wer else ""), art="ding", von=wer or "", sicher=0.8)
        E("merken", f"Tier: {name} ({to[0]})"); self.tier_gruss = dict(getattr(self, "tier_gruss", {}), **{name: time.time()})
        self.sprechen(f"Hallo {name}! Dich merke ich mir.", auftakt="freude", mensch=text, t_ende=t_ende, woertlich=True); return True

    def tier_gruessen(self):
        """Von sich aus: Hat er beim Zuschauen ein Tier gesehen, das er beim Namen kennt, grüßt er es (höchstens alle TIER_GRUSS_PAUSE). → Name oder None."""
        tg = getattr(self, "tier_gesehen", None)
        if not tg or time.time() - tg[1] > 30 or self.gast: return None
        name = tg[0]; self.tier_gesehen = None
        gruss = getattr(self, "tier_gruss", {})
        if time.time() - gruss.get(name, 0) < TIER_GRUSS_PAUSE: return None
        self.tier_gruss = dict(gruss, **{name: time.time()})
        print(f"  Tier wiedererkannt: {name}"); E("sieht", f"erkennt das Tier {name} wieder")
        self.sprechen(wahl(S_TIER).format(n=name), auftakt="freude", woertlich=True)
        return name

    def dahin_schauen(self, text, t_ende=None):
        """„Guck dahin“: Arm im Kamerabild suchen, Kopf und Augen dorthin, neues Bild ansehen, sagen, was dort ist. Beide Bilder
        bleiben auf dem Jetson. → True, wenn beantwortet; False: normaler Weg."""
        if not BILD["an"]: return False
        import contextlib
        url = kamerabild()                                  # sofort: der Arm ist nur kurz oben
        if not url: return False
        t0 = time.monotonic(); BILD["bild_bis"] = t0 + BILD_HALTEN
        self.g.zeige("neugierig", immer=True)
        vorab = threading.Thread(target=self.sprechen, args=(wahl(S_SCHAU),), kwargs={"auftakt": "neugierig", "merken": False, "woertlich": True}, daemon=True)
        vorab.start()
        def frage(aufgabe, bild, schema, n):
            with (contextlib.nullcontext() if fern_gehirn() else self.denkt), LOKAL:
                r_ = chat_json([{"role": "user", "content": mit_bild(aufgabe.format(text=text), bild)}], schema, max_tokens=n)
            return r_ if isinstance(r_, dict) else {}
        try:
            r = frage(hinschauen.FRAGE, url, hinschauen.SCHEMA, 120)
            ziel = hinschauen.blickziel(r, text)
            print(f"  Hinschauen: {r} → {ziel} ({time.monotonic() - t0:.1f} s)", flush=True)
            if not ziel:
                vorab.join(8)
                self.sprechen(wahl(hinschauen.S_WOHIN), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True); return True
            E("sieht", f"schaut hin: {ziel[2]}")
            time.sleep(blick_setzen(ziel[0], ziel[1], hinschauen.BLICK_S) + 0.4)
            url = kamerabild()
            b = frage(hinschauen.BESCHREIB, url, hinschauen.BESCHREIB_SCHEMA, 120) if url else {}
            satz = " ".join(in_saetze(sauber(str(b.get("beschreibung") or "")))[:2]).strip()
            M("Bild verstehen (dorthin schauen)", "Qwen3-VL-4B", "Jetson"); BILD["letzter_blick"] = time.monotonic()
            print(f"  Hinschauen: sieht dort „{satz}“ ({time.monotonic() - t0:.1f} s)", flush=True)
            vorab.join(8)
            self.sprechen(satz if len(satz) >= 8 else wahl(hinschauen.S_NICHTS), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
            return True
        except Exception as e:
            print("  Hinschauen nicht möglich:", repr(e)[:120]); return False
        finally:
            d = SEHEN.SICHT.get("blick_ding")
            if d: d["bis"] = min(d["bis"], time.time() + 2.0)      # noch kurz dort bleiben, dann wieder zum Menschen

    def selbst_gesehen(self, art, wie):
        """Ein Video, eine Simulation oder ein Foto von Momo ist zu sehen: Zustand setzen und Fernseh-Modus an (die Stimme im Video
        erzählt als Momo, sie spricht nicht mit ihm; antwortete er ihr Satz für Satz)."""
        neu = selbstbild.stand(art, time.time(), getattr(self, "selbst_bild", None))
        if not neu: return
        erst = not selbstbild.laeuft(getattr(self, "selbst_bild", None), time.time(), True)
        self.selbst_bild = neu
        if art != "foto": self.medien_bis = max(self.medien_bis, time.monotonic() + MEDIEN_HALTEN)
        if erst:
            print(f"  Selbstbild: erkennt sich selbst ({art}, {wie}); Sätze aus dem Video gelten nicht ihm", flush=True)
            E("sieht", f"erkennt sich selbst ({art})")

    def selbst_sehen(self, text, t_ende=None):
        """„Hier, das bist du selber“: auf den Bildschirm schauen und sagen, ob er sich erkennt („Ah, da bin ich also“
        ohne hinzusehen). Das Bild bleibt auf dem Jetson. → True, wenn beantwortet; False: normaler Weg."""
        vorab_gesagt = False
        if not BILD["an"]:                                  # Bild-Gehirn laden, dabei nicht stumm bleiben (wie bei zeigen)
            wechsel = threading.Thread(target=gehirn_wechseln, args=(LLM_BILD,), daemon=True); wechsel.start()
            self.sprechen(wahl(S_SCHAU), auftakt="neugierig"); vorab_gesagt = True
            wechsel.join(60)
            if not BILD["an"]: return False
        import contextlib
        fl = SEHEN.schirme() if hasattr(SEHEN, "schirme") else []
        if fl:                                              # der Laptop oder Bildschirm, den die Gegenstands-Suche eben gemeldet hat
            f0 = max(fl, key=lambda f: f.get("b", 0) * f.get("h", 0))
            try: time.sleep(min(1.5, blick_setzen(f0["x"], f0["y"], hinschauen.BLICK_S)) + 0.3)
            except Exception as e: print("  Selbstbild: Blick zum Bildschirm nicht möglich:", repr(e)[:80])
        else: blick_auf_ding()
        url = kamerabild(BILD_FEIN)
        if not url: return False
        t0 = time.monotonic(); BILD["bild_bis"] = t0 + BILD_HALTEN
        self.g.zeige("neugierig", immer=True)
        vorab = threading.Thread(target=self.sprechen, args=(wahl(S_SCHAU),), kwargs={"auftakt": "neugierig", "merken": False, "woertlich": True}, daemon=True)
        if not vorab_gesagt: vorab.start()
        try:
            with (contextlib.nullcontext() if fern_gehirn() else self.denkt), LOKAL:
                r = chat_json([{"role": "user", "content": mit_bild(selbstbild.FRAGE.format(text=text), url)}], selbstbild.SCHEMA, max_tokens=120)
            art, saetze, was = selbstbild.urteil(r)
            M("Bild verstehen (sich selbst erkennen)", "Qwen3-VL-4B", "Jetson"); BILD["letzter_blick"] = time.monotonic()
            print(f"  Selbstbild: {r} → {art} ({time.monotonic() - t0:.1f} s)", flush=True)
            self.selbst_gesehen(art, "gezeigt")
            if vorab.is_alive(): vorab.join(8)
            self.sprechen(wahl(saetze).format(was=was).strip(), auftakt="stolz" if art in ("video", "simulation", "foto", "spiegel") else "neugierig",
                          mensch=text, t_ende=t_ende, woertlich=True)
            return True
        except Exception as e:
            print("  Selbstbild nicht möglich:", repr(e)[:120]); return False
        finally:
            d = SEHEN.SICHT.get("blick_ding")
            if d: d["bis"] = min(d["bis"], time.time() + 2.0)

    def zeigen(self, text, art, ding, t_ende=None):
        """Jemand zeigt Momo etwas und nennt es (zeig_satz). Momo sieht hin, sagt, was er sieht, und merkt es sich unter diesem Namen
       . → True, wenn er darauf geantwortet hat; False: normaler Weg.
        art „nenn“ („Das ist …“) gilt nur mit „dein…“ oder kurz nach einem Zeigen oder einer Seh-Frage – sonst ist es ein gewöhnlicher
        Satz. Im Gäste-Modus sieht er hin, schreibt aber nichts."""
        jetzt = time.monotonic()
        du = ding.lower().startswith("dein")
        frisch = jetzt - self.zeig_t < ZEIG_FOLGE_S or jetzt - BILD.get("letzter_blick", -1e9) < ZEIG_FOLGE_S
        if not (art == "zeig" or du or frisch): return False
        wer = SEHEN.SICHT.get("person") if SEHEN else None
        if wer in (None, "?"): wer = self.stimme_person[0] if self.stimme_person[0] and time.time() - self.stimme_person[2] < 60 else None
        if wer in (None, "?") and jetzt - self.letzte < 300: wer = getattr(self, "gespraechspartner", None)
        thema, ich = zeig_namen(ding, wer)
        if not BILD["an"]:                                  # Bild-Gehirn laden, dabei nicht stumm bleiben (wie bei „Was ist das?“)
            wechsel = threading.Thread(target=gehirn_wechseln, args=(LLM_BILD,), daemon=True); wechsel.start()
            self.sprechen(wahl(S_SCHAU), auftakt="neugierig")
            wechsel.join(60)
            if not BILD["an"]: return False
        BILD["bild_bis"] = time.monotonic() + BILD_HALTEN
        self.g.zeige("neugierig", immer=True)
        t0, r, blicke = time.monotonic(), None, 0
        try:
            for versuch in (1, 2):
                r = self._zeig_blick(ding); blicke += 1
                if r is None or r.get("zu_sehen") or art != "zeig" or versuch == 2: break
                time.sleep(ZEIG_NOCHMAL_S)                  # noch nichts zu sehen: das Teil ist vielleicht erst auf dem Weg vor die Kamera
        except Exception as e:
            print("  Zeigen: Blick nicht möglich:", repr(e)[:120]); r = None
        BILD["letzter_blick"] = time.monotonic()
        beschr = " ".join(in_saetze(sauber(str((r or {}).get("beschreibung") or "")))[:2]).strip()
        if not (r and r.get("zu_sehen") and len(beschr) >= 8):
            print(f"  Zeigen: „{ding}“ genannt, im Bild aber nichts Gezeigtes erkannt ({blicke} Blick(e), {time.monotonic() - t0:.1f} s)" + ("" if art == "zeig" else ": normaler Satz"), flush=True)
            if art != "zeig": return False                  # „Das ist dein Problem“ o. Ä.: kein Zeigen, er antwortet normal
            self.zeig_t = time.monotonic(); E("sieht", f"sollte „{ding}“ ansehen, erkennt im Bild aber nichts Gezeigtes")
            self.sprechen(wahl(S_ZEIG_SEHE_NICHT).format(d=ich[0].upper() + ich[1:]), auftakt="neugierig", mensch=text, t_ende=t_ende, woertlich=True)
            return True
        self.zeig_t = time.monotonic()
        if beschr[-1] not in ".!?": beschr += "."
        eid = None if self.gast else self.mem.wiki.lernen(thema, f"Gezeigt von {wer or 'jemandem'} am {time.strftime('%d.%m.%Y')}: {ich}. {ZEIG_MARKE} {beschr}",
                                                          art="ding", von=wer or "", sicher=0.9)
        if eid: self.zuletzt_gelernt = [eid]                # „Vergiss das“ nimmt es wieder zurück (nach Rückfrage)
        self.tat = (f"{wer or 'Jemand'} hat dir gerade etwas gezeigt und es „{ding}“ genannt. Du hast hingesehen" + (" und es dir gemerkt." if eid else "."), time.time())
        print(f"  Gezeigt bekommen ({blicke} Blick(e), {time.monotonic() - t0:.1f} s): {thema} – {beschr}" + (" (gemerkt)" if eid else " (nicht gespeichert: Gäste-Modus)"), flush=True)
        E("merken" if eid else "sieht", f"gezeigt bekommen: {thema} – {beschr}")
        self.sprechen(f"Oh, {ich}! {beschr}" + (" Das merke ich mir." if eid else ""), auftakt="ueberrascht", mensch=text, t_ende=t_ende, woertlich=True)
        return True

    def zuschau_merken(self, sb, fremde=False):
        """Ein Ereignis, das Momo über zwei Blicke gesehen hat, ins Wiki: verbunden mit den bekannten Menschen, die dabei waren, mit
        Stimmung und eigenem Gefühl. Nicht im Gäste-Modus, nicht ohne bekannten Menschen im Bild (Einwilligung), dasselbe Thema
        frühestens nach ZUSCHAU_MERK_S wieder, höchstens ZUSCHAU_TAG_MAX am Tag. → Wiki-Nummer oder None."""
        namen = [n for n in (sb.get("namen") or []) if n and n != "?"]
        if self.gast or not namen: return None
        heute = time.strftime("%d.%m.%Y")
        self.zs_gemerkt = [x for x in self.zs_gemerkt if x[2] == heute]
        if len(self.zs_gemerkt) >= ZUSCHAU_TAG_MAX: return None
        if any(time.time() - t < ZUSCHAU_MERK_S and themen_gleich(th, sb["thema"]) for th, t, _ in self.zs_gemerkt): return None
        text = f"Am {heute} gegen {time.strftime('%H:%M')} Uhr habe ich zugesehen: {sb['geschehen']}"
        if fremde: text += " Jemand, den ich nicht kenne, war auch dabei."
        if sb.get("warum"): text += f" Wozu: {sb['warum']}"
        if sb.get("stimmung") not in (None, "", "unklar") and sb.get("merk"): text += f" Die Stimmung war {sb['stimmung']}; {sb['merk']}."
        elif sb.get("merk"): text += f" Dazu: {sb['merk']}."
        if sb.get("besser"): text += f" Mein Gedanke dazu: {sb['besser']}"
        eid = self.mem.wiki.lernen(f"{heute}: {sb['thema']}", text, art="ereignis", ueber=namen, sicher=0.6)
        if eid:
            self.zs_gemerkt.append((sb["thema"], time.time(), heute))
            E("merken", f"zugesehen ({', '.join(namen)}): {sb['thema']}: {sb['geschehen']}")
        return eid

    def zuschau_nachschlagen_los(self, thema):
        threading.Thread(target=self.zuschau_nachschlagen, args=(thema,), daemon=True).start()

    def zuschau_nachschlagen(self, thema):
        """Was er im Fernseher gesehen hat (Doku, Nachrichten, oder nicht verstanden), schlägt er selbst im Internet nach und legt ein bis
        zwei Sätze als Wissen ab. Nur zu Fernsehen: was im Raum passiert, geht nicht an eine Suchmaschine – da fragt er den Menschen.
        Namen von Menschen, die er kennt, werden aus der Anfrage geschwärzt (wissen.suchen). Nicht im Gäste-Modus; frühestens alle
        ZUSCHAU_SUCH_PAUSE, höchstens ZUSCHAU_SUCH_TAG am Tag. → Wiki-Nummer oder None."""
        if self.gast or not wissen.SUCHE or not thema or len(thema) < 4: return None
        heute = time.strftime("%d.%m.%Y")
        self.zs_such = [x for x in getattr(self, "zs_such", []) if x[1] == heute]
        if len(self.zs_such) >= ZUSCHAU_SUCH_TAG or any(time.time() - t < ZUSCHAU_SUCH_PAUSE for t, _, _ in self.zs_such): return None
        if any(themen_gleich(th, thema) for _, _, th in self.zs_such): return None
        self.zs_such.append((time.time(), heute, thema))
        schwarz = (SEHEN.namen() if SEHEN else []) + self.mem.personen()
        r = wissen.suchen(thema, schwarz, False, ereignis=E)
        if not r.startswith("Suchergebnisse"):
            print(f"  Nachgeschlagen (Fernsehen: {thema}): nichts gefunden", flush=True); return None
        with self.denkt:
            j = chat_json([{"role": "system", "content": NACHSCHLAG_SYSTEM}, {"role": "user", "content": f"Thema: {thema}\n{r[:3000]}"}], NACHSCHLAG_SCHEMA, max_tokens=200)
        satz = " ".join(in_saetze(sauber(str((j or {}).get("text") or "")))[:2]).strip()
        if len(satz) < 15:
            print(f"  Nachgeschlagen (Fernsehen: {thema}): nichts Brauchbares in den Treffern", flush=True); return None
        eid = self.mem.wiki.lernen(thema, f"Am {heute} im Fernsehen gesehen und selbst nachgeschlagen: {satz}", art="wissen", von="Internet", sicher=0.6)
        if eid:
            print(f"  Nachgeschlagen (Fernsehen: {thema}): {satz}", flush=True); E("merken", f"nachgeschlagen: {thema}: {satz}")
            self.tat = (f"Du hast etwas im Fernsehen gesehen und dazu im Internet nachgeschlagen: {thema}", time.time())
        return eid

    def zuschau_ergebnis(self, r, quelle, namen=(), fremde=False, dauer=0.0):
        """Was das Seh-Modell zum Bild gesagt hat, verarbeiten: Lage, Gefühl, Gedächtnis (siehe oben bei ZUSCHAU_TAKT).
        → das Gesehene als dict oder None, wenn nichts Besonderes passiert."""
        r = r if isinstance(r, dict) else {}
        wo = "Fernseher" if quelle == "tv" else "Raum"
        if quelle != "tv" and not self.gast:                # ein Tier, das er beim Namen kennt (tier_zeigen)? Dann grüßt er es gleich (von_sich_aus)
            tn = tier_im_text(tiere_bekannt(self.mem.wiki), f"{r.get('geschehen') or ''} {' '.join(map(str, r.get('dinge') or []))}")
            if tn: self.tier_gesehen = (tn, time.time())
        gesch = " ".join(in_saetze(sauber(str(r.get("geschehen") or "")))[:1]).strip()
        thema = " ".join(str(r.get("thema") or "").split()).strip(" .")[:60]
        dinge_ = [str(d).strip(" .")[:40] for d in (r.get("dinge") or [])[:4] if str(d).strip(" .")]
        stimmung = r.get("stimmung") if r.get("stimmung") in STIMMUNGEN else "unklar"
        if not (r.get("passiert") and len(gesch) >= 12 and thema):
            self.zs_vor = None
            BILD["zuschau_leer"] = BILD.get("zuschau_leer", 0) + 1      # nichts los: der nächste Blick kommt später (bis zum Vierfachen des Takts)
            print(f"  Zugeschaut ({wo}, {dauer:.1f} s): nichts Besonderes", flush=True); return None
        BILD["zuschau_leer"] = 0
        if gesch[-1] not in ".!?": gesch += "."
        um_mich = quelle != "tv" and bool(re.search(r"\bmomos?\b", f"{gesch} {thema} {' '.join(dinge_)}", re.I))
        if quelle != "tv" and r.get("momo_auf_bildschirm") is True:      # auf dem Laptop oder Handy im Bild ist er selbst zu sehen
            self.selbst_gesehen("video", "beim Zuschauen"); um_mich = True
        versteht, gefaellt = r.get("versteht") is not False, bool(r.get("gefaellt"))
        art = r.get("art") if quelle == "tv" and r.get("art") in TV_ARTEN else "unklar"
        satz_ = lambda t: (lambda x: x + ("" if not x or x[-1] in ".!?" else "."))(" ".join(in_saetze(sauber(str(t or "")))[:1]).strip()[:160])
        warum, besser = satz_(r.get("warum")), ("" if quelle == "tv" else satz_(r.get("besser")))
        ausdruck, schritt, merk, lage = zuschau_gefuehl(stimmung, um_mich, gefaellt, versteht, getattr(self, "zs_ausdruck", None))
        self.zs_ausdruck = ausdruck
        sb = {"geschehen": gesch, "thema": thema, "dinge": dinge_, "stimmung": stimmung, "merk": merk, "lage": lage, "quelle": quelle,
              "namen": [n for n in namen if n and n != "?"], "t": time.time(), "versteht": versteht, "warum": warum, "besser": besser, "art": art}
        self.blick_szene = sb
        if ausdruck in AUSDRUECKE and not self.spricht.is_set():
            self.g.zeige(ausdruck)                                                       # Gefühl zeigen, ohne zu reden
            self.gesicht_grund = (ausdruck, f"du gerade zuschaust ({thema})", time.monotonic())      # „Warum schaust du so?“ kann er beantworten
        self.laune = min(1.0, max(0.0, self.laune + schritt))
        gemerkt = None
        if quelle == "tv":
            # Bild und Ton zusammen: die Zeile geht zu den mitgehörten Sätzen, fernsehen_merken wertet beides gemeinsam aus
            # Werbung merkt er sich nicht; die Art der Sendung steht dabei, damit eine Doku als Wissen und ein Film als Film abgelegt wird
            if TV_MERKEN and not self.gast and art != "werbung":
                marke = "[Bild im Fernseher" + (f", {art[0].upper()}{art[1:]}" if art != "unklar" else "") + "]"
                self.tv = (self.tv + [(time.time(), f"{marke} {gesch}" + (f" (Stimmung: {stimmung})" if stimmung != "unklar" else ""))])[-TV_MAX:]
            # Doku und Nachrichten, oder etwas nicht verstanden (kein Film): selbst nachschlagen, im Hintergrund
            if art in TV_LERNEN or (not versteht and art not in TV_ERFUNDEN + ("werbung",)):
                self.zuschau_nachschlagen_los(thema)
        else:
            if not versteht: self.zs_frage = {"thema": thema, "geschehen": gesch, "t": time.monotonic()}      # nachfragen, wenn der Mensch Zeit hat (von_sich_aus)
            vor, self.zs_vor = self.zs_vor, (thema, time.monotonic())
            if vor and time.monotonic() - vor[1] < 3 * ZUSCHAU_TAKT and themen_gleich(vor[0], thema) and not getattr(self, "dran", None):      # hält über zwei Blicke an: kein Zufallsfund
                gemerkt = self.zuschau_merken(sb, fremde)
        print(f"  Zugeschaut ({wo}, {dauer:.1f} s): {gesch} [Thema: {thema}" + (f"; Sendung: {art}" if art != "unklar" else "") + (f"; Stimmung: {stimmung}" if stimmung != "unklar" else "")
              + (f"; Momo zeigt: {ausdruck}" if ausdruck else "") + ("" if versteht else "; nicht verstanden") + (f"; wozu: {warum}" if warum else "") + (f"; besser: {besser}" if besser else "") + "]"
              + (" (gemerkt)" if gemerkt else ""), flush=True)
        E("sieht", f"schaut zu ({wo}): {gesch}" + (f" Stimmung: {stimmung}." if stimmung != "unklar" else ""))
        return sb

    def dran_schritt(self, r, sb, namen=(), fremde=False, jetzt=None):
        """Nach jedem Blick in den Raum: Dranbleiben beginnen, fortführen oder beenden (siehe DRAN_TAKT).
        → "weiter" (bald wieder hinsehen), "fertig" (Zusammenhang abgelegt) oder None (kein Dranbleiben)."""
        jetzt = time.monotonic() if jetzt is None else jetzt
        r = r if isinstance(r, dict) else {}
        d = getattr(self, "dran", None)
        if d is None:
            if not (sb and r.get("handarbeit")): return None
            d = self.dran = {"seit": jetzt, "namen": list(sb.get("namen") or []), "fremde": fremde, "schritte": [], "dinge": [],
                             "ziel": "", "ziel_vermutet": "", "warum": "", "verstanden_n": 0, "leer_n": 0, "blicke": 0, "gefragt": False,
                             "thema": sb.get("thema", "")}
            print(f"  Dranbleiben: {' und '.join(d['namen']) or 'jemand'} arbeitet mit den Händen ({d['thema']}) – Momo schaut genauer hin", flush=True)
        for n_ in (sb or {}).get("namen") or []:
            if n_ not in d["namen"]: d["namen"].append(n_)
        d["fremde"] = d["fremde"] or fremde
        if not sb or not r.get("passiert"):
            d["leer_n"] += 1
            return self.dran_abschluss("es passiert nichts mehr") if d["leer_n"] >= DRAN_ENDE_LEER else "weiter"
        d["leer_n"] = 0; d["blicke"] += 1
        if not any(difflib.SequenceMatcher(None, x.lower(), sb["geschehen"].lower()).ratio() > 0.85 for x in d["schritte"]):      # neuer Schritt
            d["schritte"] = (d["schritte"] + [sb["geschehen"]])[-12:]
        for x in sb.get("dinge") or []:
            if x.lower() not in (y.lower() for y in d["dinge"]): d["dinge"] = (d["dinge"] + [x])[-10:]
        ziel = " ".join(str(r.get("ziel") or "").split()).strip(" .")[:60]
        if sb.get("versteht") and ziel:
            d["verstanden_n"] = d["verstanden_n"] + 1 if d["ziel"] and themen_gleich(d["ziel"], ziel) else 1
            d["ziel"], d["warum"] = ziel, sb.get("warum") or d["warum"]
        else:
            d["verstanden_n"] = 0
            if ziel: d["ziel_vermutet"] = ziel
        if SEHEN and r.get("wo_x") in DRAN_ORT_X and r.get("wo_y") in DRAN_ORT_Y:     # auf die Arbeit schauen, bis zum nächsten Blick
            t_ = time.time()
            SEHEN.SICHT["blick_ding"] = {"x": DRAN_ORT_X[r["wo_x"]], "y": DRAN_ORT_Y[r["wo_y"]], "t": t_, "bis": t_ + DRAN_TAKT + 15}
        if d["verstanden_n"] >= DRAN_VERSTANDEN: return self.dran_abschluss("verstanden")
        if d["blicke"] >= DRAN_FRAGEN_NACH and not d["gefragt"] and not d["ziel"]:
            self.zs_frage = {"thema": d["thema"], "geschehen": sb["geschehen"], "t": time.monotonic()}      # fragt, sobald der Mensch Zeit hat
            d["gefragt"] = True
            print(f"  Dranbleiben: nach {d['blicke']} Blicken noch nicht verstanden – fragt nach, wenn Zeit ist", flush=True)
        if jetzt - d["seit"] > DRAN_MAX_S: return self.dran_abschluss("lange genug zugeschaut")
        return "weiter"

    def dran_abschluss(self, grund):
        """Dranbleiben beenden und den Zusammenhang ablegen: was entstanden ist, in welchen Schritten, womit, wozu. → "fertig" """
        d, self.dran = getattr(self, "dran", None), None
        if SEHEN: SEHEN.SICHT.pop("blick_ding", None)
        if not d: return "fertig"
        minuten = max(1, round((time.monotonic() - d["seit"]) / 60))
        namen = [n for n in d["namen"] if n and n != "?"]
        ziel = d["ziel"] or d["ziel_vermutet"]
        print(f"  Dranbleiben beendet ({grund}, {minuten} min, {d['blicke']} Blicke): Ziel {ziel or 'nicht erkannt'}"
              + ("" if d["ziel"] else " (nicht sicher verstanden)"), flush=True)
        if grund == "verstanden" and "freude" in AUSDRUECKE and not self.spricht.is_set(): self.g.zeige("freude")
        if self.gast or not namen or len(d["schritte"]) < 2: return "fertig"
        heute = time.strftime("%d.%m.%Y")
        text = (f"Am {heute} habe ich {' und '.join(namen)} etwa {minuten} Minuten lang genau zugesehen"
                + (f": Es entstand {ziel}." if d["ziel"] else (f"; vielleicht entstand {ziel}, sicher verstanden habe ich es nicht." if ziel else "; was entstand, habe ich nicht verstanden."))
                + " Die Schritte: " + " ".join(d["schritte"][-8:]))
        if d["dinge"]: text += " Dabei waren: " + ", ".join(d["dinge"][:8]) + "."
        if d["warum"]: text += f" Wozu: {d['warum']}"
        if d["fremde"]: text += " Jemand, den ich nicht kenne, war auch dabei."
        eid = self.mem.wiki.lernen(f"{heute}: {ziel or d['thema']}", text, art="ereignis", ueber=namen, sicher=0.7 if d["ziel"] else 0.5)
        if eid:
            E("merken", f"zugesehen und gelernt ({', '.join(namen)}): {ziel or d['thema']}")
            self.tat = (f"Du hast {' und '.join(namen)} beim Arbeiten zugesehen" + (f" und verstanden: {ziel}" if d["ziel"] else ""), time.time())
        return "fertig"

    def zuschauen(self):
        """Eigener Faden: ansehen, was vor ihm oder im Fernseher passiert (siehe oben bei ZUSCHAU_TAKT). Nur wenn jemand da ist oder ein
        Bildschirm läuft, sich das Bild geändert hat und gerade niemand spricht. Denkt Momo lokal und ist das Seh-Modell nicht geladen,
        sieht er nicht hin (das Rede-Gehirn bleibt). Mit großem Gehirn lädt er das Seh-Modell und behält es, solange jemand da ist."""
        time.sleep(40)
        while True:
            time.sleep(3)
            try:
                if SEHEN is None: continue
                jetzt = time.monotonic()
                p, g_ = SEHEN.SICHT.get("person"), SEHEN.SICHT.get("gesicht")
                frisch_g = bool(g_ and time.time() - g_["t"] < 3)
                andere = SEHEN.SICHT.get("andere")
                andere = andere if andere and time.time() - andere["t"] < 5 else None
                if frisch_g and p not in (None, "?"): self.zs_bekannt = (p, jetzt)
                if (frisch_g and p == "?") or (andere and andere.get("fremd")): self.zs_fremd_t = jetzt
                if not (ZUSCHAUEN and BILD["da"]) or self.zustand == "schlaeft" or self.spricht.is_set() or self.denkt.locked(): continue
                if mensch_spricht_gerade(): continue                 # Whisper zuerst
                if jetzt - max(self.letzte, HOER["zuletzt"]) < ZUSCHAU_STILL_S: continue
                if not (BILD["an"] or fern_gehirn()): continue
                nah = SEHEN.war_nah(20.0) if hasattr(SEHEN, "war_nah") else False
                tv = not nah and hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft(30)
                dran_ = getattr(self, "dran", None)
                if dran_ and not (nah or frisch_g):
                    if jetzt - dran_.setdefault("weg_t", jetzt) > DRAN_WEG_S: self.dran_abschluss("niemand mehr da")
                    continue
                if dran_: dran_.pop("weg_t", None)
                if not (tv or nah or frisch_g): continue
                takt_ = DRAN_TAKT if dran_ and not tv else (ZUSCHAU_TAKT_TV if tv else ZUSCHAU_TAKT) * min(4, 1 + BILD.get("zuschau_leer", 0))
                if jetzt - BILD.get("zuschau_t", -1e9) < takt_: continue
                anders, bild_neu = SEHEN.geaendert(BILD.get("zuschau_bild"), 0.02 if dran_ else 0.04)
                if not anders: continue
                url = kamerabild(BILD_FEIN if tv else None)      # Bildschirm-Inhalt braucht das feinere Bild
                if not url: continue
                BILD["zuschau_bild"], BILD["zuschau_t"] = bild_neu, jetzt
                namen = set() if tv else {self.zs_bekannt[0] if jetzt - self.zs_bekannt[1] < ZUSCHAU_BEKANNT_S else None} | set((andere or {}).get("namen") or [])
                namen = sorted(n for n in namen if n and n != "?")
                fremde = not tv and jetzt - self.zs_fremd_t < ZUSCHAU_BEKANNT_S
                frage = zuschau_frage("tv" if tv else "raum", namen, fremde, [] if self.gast or tv else gezeigt_liste(self.mem.wiki, 4),
                                      [t for z, t in self.tv[-4:] if time.time() - z < 120 and not t.startswith("[Bild")] if tv else [],
                                      None if tv else getattr(self, "dran", None))
                t0 = time.monotonic()
                import contextlib
                with (contextlib.nullcontext() if fern_gehirn() else self.denkt), LOKAL:
                    if not BILD["an"] and not gehirn_wechseln(LLM_BILD): continue
                    # Solange jemand da ist, bleibt das Seh-Modell geladen: sonst kostet jeder Blick zwei Modellwechsel (am Gerät je 7–8 s)
                    BILD["bild_bis"] = max(BILD["bild_bis"], time.monotonic() + ZUSCHAU_TAKT + 60)
                    r = chat_json([{"role": "user", "content": mit_bild(frage, url)}], ZUSCHAU_SCHEMA, max_tokens=300)      # 300: vier Felder mehr seit 06.12. (Dranbleiben)
                M("Bild verstehen (Zuschauen)", "Qwen3-VL-4B", "Jetson")
                sb_ = self.zuschau_ergebnis(r, "tv" if tv else "raum", namen, fremde, time.monotonic() - t0)
                if not tv: self.dran_schritt(r, sb_, namen, fremde)
            except Exception as e:
                print("  Zuschauen:", repr(e)[:140]); time.sleep(60)

    def raum_ansehen(self):
        """Eigener Faden (nur mit Bild-Gehirn): alle paar Minuten, wenn niemand spricht, das Kamerabild ansehen, die
        Gegenstände benennen (ohne feste Liste) und mit „wofür“ im Wiki ablegen. Im Gäste-Modus wird nichts geschrieben."""
        if self.gast: return
        time.sleep(60)
        w = self.mem.wiki
        n = w.zweifelhaft_machen()
        if n: print(f"  Wiki: {n} nur einmal gesehene Gegenstände gelten als unbestätigt, bis Momo sie wieder sieht", flush=True)
        while True:
            time.sleep(10)
            try:
                if not BILD["da"] or self.zustand == "schlaeft" or self.spricht.is_set() or self.denkt.locked(): continue
                if mensch_spricht_gerade(): continue                 # Whisper zuerst
                still = time.monotonic() - max(self.letzte, HOER["zuletzt"])
                if GEHIRN_MODUS == "wechsel" and BILD["an"] and time.monotonic() > BILD["bild_bis"] and still > 20 and not bild_bleibt():
                    with self.denkt: gehirn_wechseln(LLM)          # nach einer Seh-Frage zurück zum Rede-Gehirn
                    continue
                if still < (90 if GEHIRN_MODUS == "wechsel" else 30): continue                  # gerade im Gespräch
                g_ = SEHEN.SICHT.get("gesicht") if SEHEN else None
                if GEHIRN_MODUS == "wechsel" and g_ and time.time() - g_["t"] < 30: continue   # jemand ist da: das Rede-Gehirn bleibt
                if time.monotonic() - BILD.get("raum_t", -1e9) < RAUM_TAKT: continue
                # Nur hinsehen, wenn sich der Raum seit dem letzten Blick verändert hat und das Bild gerade ruhig ist

                anders, bild_neu = SEHEN.geaendert(BILD.get("raum_bild"), 0.06) if SEHEN else (True, None)
                if not anders: continue
                ruhig, _ = SEHEN.geaendert(BILD.get("raum_vorher"), 0.02) if SEHEN else (False, None)
                BILD["raum_vorher"] = bild_neu
                if ruhig: continue                              # es bewegt sich noch etwas: beim nächsten Durchgang wieder prüfen
                url = kamerabild(RAUM_BREITE)
                if not url: continue
                BILD["raum_bild"] = bild_neu
                BILD["raum_t"] = time.monotonic()
                t = time.monotonic()
                # Der Raum-Blick hielt die Antwort 47,7 s auf (Modellwechsel hin 6 s, zurück 39 s), obwohl
                # das große Gehirn in 0,8 s antwortete. Denkt Momo über das große Gehirn, belegt der Raum-Blick nur noch das
                # lokale Modell (LOKAL) und nicht mehr das Reden (self.denkt).
                import contextlib
                with (contextlib.nullcontext() if fern_gehirn() else self.denkt), LOKAL:
                    war_text = not BILD["an"]
                    if war_text and not gehirn_wechseln(LLM_BILD): continue
                    try:
                        r = chat_json([{"role": "user", "content": mit_bild(RAUM_FRAGE, url)}], RAUM_SCHEMA, max_tokens=400)
                    finally:
                        if war_text and GEHIRN_MODUS == "wechsel" and not bild_bleibt(): gehirn_wechseln(LLM)
                neu, vielleicht, kannte, n_blick = [], [], [], 0
                for d in (r.get("dinge") or [])[:6]:
                    name, wofuer = str(d.get("name", "")).strip(" .").strip(), str(d.get("wofuer", "")).strip()
                    name = artikel_richtig(name)                     # „ein Kaffeemaschine neu gelernt“
                    kurz = re.sub(r"^(ein|eine|einen|der|die|das|zwei|drei|mehrere)\s+", "", name, flags=re.I)
                    if len(kurz) < 3 or len(kurz) > 40 or re.search(r"mensch|person|mann|frau|kind|gesicht|hand|finger", kurz, re.I): continue
                    # erst beim zweiten Blick gilt ein Gegenstand als gesehen (das Bild-Gehirn rät sonst: „Kaffeefilter“, „Fensterläufer“)
                    stand = w.gesehen(kurz, f"{name[0].upper()}{name[1:]} habe ich am {time.strftime('%d.%m.%Y')} gesehen. {wofuer}".strip())
                    n_blick += 1
                    if stand == "bestaetigt": neu.append(name); E("merken", f"gesehen (zweimal): {name} – {wofuer}")
                    elif stand == "neu": vielleicht.append(name)
                    else: kannte.append(kurz)
                # Erkennt er den Raum wieder? Ja ab zwei Dingen, die er schon sicher kannte; fremd, wenn er von mindestens drei keines kannte.
                BILD["raum_kennt"] = ("ja" if len(kannte) >= 2 else "nein" if n_blick >= 3 and not kannte and not neu else "", kannte[:3], time.time())
                alle = sorted(e["thema"] for e in w.alle() if e["art"] == "ding" and e["sicher"] >= 0.6)
                if neu:
                    w.lernen("Mein Raum", raum_satz(alle), art="ort")
                if vielleicht: print("  Raum: einmal gesehen, noch nicht gemerkt: " + ", ".join(vielleicht), flush=True)
                self.tat = ("Du hast dir den Raum angesehen" + (" und neu gesehen: " + ", ".join(neu) + "." if neu else ", nichts Neues."), time.time())
                print(f"  Raum angesehen ({time.monotonic() - t:.1f} s): " + (", ".join(neu) + " neu gelernt" if neu else "nichts Neues"), flush=True)
            except Exception as e:
                print("  Raum ansehen:", repr(e)[:160]); time.sleep(120)

    def dinge_merken(self):
        """Eigener Faden: jeden Gegenstand, den Momo zum ersten Mal sicher sieht, im Wiki ablegen (
        „Gedächtnis ist leer, obwohl er Sachen findet“). Keine Personendaten; im Gäste-Modus wird nichts geschrieben."""
        if self.gast: return
        w = self.mem.wiki
        if f"selbst {KOERPER_STAND}" not in w.themen():           # Wissen über den eigenen Körper, einmal je Stand
            for thema, satz in KOERPER: w.lernen(thema, satz, art="wissen", von=BESITZER or "Momo")
            w.lernen(f"Selbst {KOERPER_STAND}", f"Stand meines Wissens über meinen Körper: {KOERPER_STAND}.", art="wissen")
            print(f"  Wiki: Wissen über den eigenen Körper abgelegt ({len(KOERPER)} Einträge, Stand {KOERPER_STAND})", flush=True)
        # Der Raum-Eintrag sagt, ob das sein Zuhause ist (ändert sich mit Standort/Zuhause in den Einstellungen): beim Start nachführen
        try:
            alle0 = sorted(e["thema"] for e in w.alle() if e["art"] == "ding" and e["sicher"] >= 0.6)
            if alle0 and not any(e["art"] == "ort" and e["text"] == raum_satz(alle0) for e in w.alle()): w.lernen("Mein Raum", raum_satz(alle0), art="ort")
        except Exception as e: print("  Raum-Eintrag:", repr(e)[:100])
        if os.environ.get("MOMO_DINGE_MERKEN", "0") != "1": return     # die schnelle Erkennung meldet zu viele Fehlfunde
        bekannt = w.themen("ding")                                     # (Skateboard, Koffer): gemerkt wird nur über das Bild-Gehirn
        raum = {e["text"].split(" habe ich am ")[0] for e in w.alle() if e["art"] == "ding" and " habe ich am " in e["text"]}
        raum = {x[0].lower() + x[1:] for x in raum if x}
        oft, gs_nr, gs_t = {}, -1, 0.0
        while True:
            time.sleep(5)
            try:
                if SEHEN and SEHEN.SICHT.get("dinge") and SEHEN.SICHT.get("dinge_nr", 0) != gs_nr:      # wann und wo zuletzt gesehen (für „Wo ist …?“)
                    gs_nr = SEHEN.SICHT.get("dinge_nr", 0)
                    if not hasattr(self, "gesehen_zuletzt"): self.gesehen_zuletzt = gesehen_laden()
                    gesehen_merken(self.gesehen_zuletzt, SEHEN.SICHT["dinge"])
                    if not self.gast and time.time() - gs_t > 60: gs_t = time.time(); gesehen_sichern(self.gesehen_zuletzt)
                for d in (SEHEN.SICHT.get("dinge") or []) if SEHEN else []:
                    name = d["name"].split(" ", 1)[-1]
                    if d["klasse"] == 0 or d["sicher"] < 0.6 or name.lower() in bekannt: continue
                    # erst merken, wenn er den Gegenstand in drei verschiedenen Suchen gesehen hat (Fehlfunde kommen einzeln)
                    oft.setdefault(name, set()).add(SEHEN.SICHT.get("dinge_nr", 0))
                    if len(oft[name]) < 3: continue
                    bekannt.add(name.lower())
                    satz = f"{d['name'][0].upper()}{d['name'][1:]} habe ich am {time.strftime('%d.%m.%Y')} zum ersten Mal gesehen."
                    if w.lernen(name, satz, art="ding", sicher=d["sicher"]):
                        print(f"  Gelernt (gesehen): {name}", flush=True); E("merken", f"zum ersten Mal gesehen: {d['name']}")
                        # Der Raum als ein Eintrag, der mitwächst (der alte Stand wird überholt, bleibt nachlesbar)
                        raum.add(d["name"])
                        w.lernen("Mein Raum", raum_satz(sorted(raum)), art="ort")
            except Exception as e:
                print("  Dinge merken:", repr(e)[:120]); time.sleep(30)

    def lernen(self, grund="", person=None):
        """Nach dem Gespräch: das Gehirn zieht aus dem, was die Menschen gesagt haben, die neuen Fakten und legt sie im
        Wiki ab (wiki.py). Nur wenn Momo die Person kennt (Einwilligung beim Kennenlernen), nie im Gäste-Modus.
        Läuft in der Gesprächspause, nicht während Momo antwortet. → Zahl der neuen/bestätigten Einträge."""
        if self.gast or self.lernt.locked(): return 0
        with self.lernt:
            neu = [m for m in self.verlauf if id(m) not in self.gelernt]
            fertig = lambda: self.gelernt.__ior__({id(m) for m in neu}) and self.gelernt.intersection_update({id(m) for m in self.verlauf})
            neu = [m for m in neu if id(m) not in self.unsicher]
            mit, self.mitgehoert = self.mitgehoert, []
            if mit and not person: person = mit[-1][1]
            neu = [{"role": "user", "content": t} for _, _, t in mit] + neu      # Mitgehörtes zuerst, es ist älter
            mensch = [m for m in neu if m["role"] == "user" and not m["content"].startswith("(")]
            self.unsicher.intersection_update({id(m) for m in self.verlauf})
            if not mensch: fertig(); return 0
            bekannt = set(SEHEN.namen()) if SEHEN else set()
            if STIMMEN: bekannt |= {n for n, _ in STIMMEN._BEKANNT}
            person = person or self.gespraechspartner
            if person not in bekannt: fertig(); return 0                       # niemand Bekanntes: nichts merken
            text = "\n".join(("Mensch" if m["role"] == "user" else "Momo") + ": " + m["content"] for m in neu
                             if m["role"] in ("user", "assistant") and not m["content"].startswith("("))[-2500:]
            try:
                with self.denkt:
                    r = chat_json([{"role": "system", "content": LERN_SYSTEM.format(person=person, bekannt=", ".join(sorted(bekannt)))},
                                   {"role": "user", "content": text}], LERN_SCHEMA)
            except Exception as e:
                print("  Lernen:", repr(e)[:120]); return 0
            fertig()
            n, gid = 0, None
            gesagt = wiki_kern(" ".join(m["content"] for m in mensch))
            for e in (r.get("eintraege") or [])[:8]:
                thema, satz, art = str(e.get("thema", "")).strip(), str(e.get("text", "")).strip(), str(e.get("art", "wissen"))
                ueber = str(e.get("ueber", "")).strip()
                if not thema or len(satz) < 8 or re.match(r"(ich|momo)\b", satz, re.I): continue
                if KOSENAME_TEXT.search(f"{thema} {satz}"):       # „Momo heißt jetzt Momi“: Kosename, kein neuer Name
                    print(f"  Nicht gelernt (Momi ist nur ein Kosename, Momos Name bleibt): {thema}: {satz}"); continue
                # Namen und Identität bekannter Menschen stehen fest (Kennenlernen mit Einwilligung). Aus Gesprächen nie übernehmen:
                # „Tom nennt seinen Namen Max“ – ein Besucher hatte Momo veralbert.
                if name_behauptung(thema, satz) and (ueber in bekannt or person in bekannt):
                    print(f"  Nicht gelernt (Name eines bekannten Menschen kommt nur aus dem Kennenlernen): {thema}: {satz}"); continue
                # Nur Belegtes: mindestens ein Inhaltswort des Eintrags muss der Mensch wirklich gesagt haben
                import wiki
                if not any(wiki._kern(w)[:5] in gesagt for w in wiki._woerter(satz) if w.lower() != person.lower()): continue
                kern_e = {wiki._kern(w)[:5] for w in wiki._woerter(satz) if w.lower() != person.lower()}
                quelle = max((m["content"] for m in mensch), key=lambda t: len(kern_e & {wiki._kern(w)[:5] for w in wiki._woerter(t)}), default="")
                if len(re.findall(r"\w+", quelle)) < 4 and len(kern_e & {wiki._kern(w)[:5] for w in wiki._woerter(quelle)}) < 2: continue
                if re.search(r"\b(du|dein\w*|dir|dich)\b", quelle, re.I) and not re.search(r"\b(ich|mein\w*|mir|mich|wir|unser\w*)\b", quelle, re.I):
                    thema, satz, art, ueber = "Momo", f"{person} hat zu Momo gesagt: {quelle.strip()}", "wissen", ""
                if gid is None: gid = self.mem.wiki.gespraech([person], str(r.get("zusammenfassung", "")))
                wer = [ueber] if ueber in bekannt else [person] if art == "person" or not ueber else []
                eid = self.mem.wiki.lernen(thema, satz, art=art, ueber=wer, von=person, gespraech=gid)
                if eid:
                    self.zuletzt_gelernt = (self.zuletzt_gelernt + [eid])[-5:] if n else [eid]
                    self.tat = (f"Du hast dir aus dem Gespräch mit {person} gemerkt: {satz}", time.time())
                    n += 1; print(f"  Gelernt: {thema}: {satz}" + (f"  (über {', '.join(wer)})" if wer else "")); E("merken", f"{thema}: {satz}")
            # Worüber gesprochen wurde, auch ohne neue Einträge:
            # Bisher entstand die Gesprächs-Zusammenfassung nur zusammen mit einem Eintrag; am 05.12. gab es keinen, also wusste er am
            # nächsten Tag nichts vom Gespräch (Anknüpfen beim Begrüßen liest diese Zusammenfassung).
            zf_ = " ".join(str(r.get("zusammenfassung") or "").split())
            if gid is None and len(zf_) >= 15 and len(mensch) >= 2:
                gid = self.mem.wiki.gespraech([person], zf_)
                if gid: print(f"  Gespräch gemerkt (ohne neue Einträge): {zf_[:120]}", flush=True)
            if n: print(f"Wiki: {n} Einträge aus dem Gespräch mit {person} ({grund})  – Stand {self.mem.wiki.zahlen()}")
            return n

    def wege_melden(self):
        """Sagt der Live-Ansicht, über welches Modell jeder Schritt einer Antwort im Moment laufen würde."""
        q = fern_gehirn()
        if q: B("Denken (Antwort)", str(q.get("MODELL", "?")), f"Server {q.get('NAME')}")
        else: B("Denken (Antwort)", _lokal_name(), "Jetson")
        B("Hören (Sprache → Text)", "Whisper large-v3-turbo", "Jetson")
        if getattr(self, "stimme", None): B("Sprechen (Text → Stimme)", "VieNeu" if getattr(self.stimme, "rede_sprache", "de") == "vi" else "Pocket TTS", "Jetson")
        if wissen.SUCHE: B("Internetsuche", "SearXNG auf dem Jetson → Bing, DuckDuckGo, Wikipedia", "Internet")

    def leben(self):
        """Läuft immer: Einschlafen, Müdigkeit, Leerlauf (Umschauen, Antennen spielen), Schlaf auffrischen.
        Im Schlaf alle 15 s „schlafend“ schicken: sonst wechselt die Firmware nach 30 s ohne Befehl selbst die Stimmung."""
        aufgefrischt, weg_t = 0.0, 0.0
        while True:
            time.sleep(0.5)
            if time.monotonic() - weg_t > 2:              # Live-Ansicht: wer gerade hören, denken, nachschlagen und sprechen würde
                weg_t = time.monotonic()
                try: self.wege_melden()
                except Exception: pass
            try: self.alltag_takt()                       # Timer, Wecker, Erinnerungen: auch im Schlaf und bei „Sei still“
            except Exception as e: print("  Alltag:", repr(e)[:120])
            try: self.lektion_takt()                      # Unterricht: zehn Minuten still → Stunde endet und wird gespeichert
            except Exception as e: print("  Unterricht:", repr(e)[:120])
            try: self.dunkel_ansprechen()                 # Gesicht zu dunkel zum Erkennen → nachfragen statt „Wer bist du?“
            except Exception as e: print("  Dunkel:", repr(e)[:120])
            try: self.filmen_reagieren()                  # Handy auf ihn gerichtet → wird gefilmt, reagiert einmal
            except Exception as e: print("  Gefilmt werden:", repr(e)[:120])
            try: self.tier_fragen()                       # unbekanntes Tier zweimal im Bild → nach dem Namen fragen
            except Exception as e: print("  Tier:", repr(e)[:120])
            try: self.profil_takt()                       # Handy bei einem Bekannten gesehen → Personenprofil
            except Exception as e: print("  Profil:", repr(e)[:120])
            try: self.koerper_takt()                      # Gelenke werden im Dashboard eingerichtet: spüren, was sich wohin bewegt
            except Exception as e: print("  Körpergefühl:", repr(e)[:120])
            try: self.lauf_ansage_takt()                  # scharf, Laufen aus, Taste fehlt: Momo sagt es
            except Exception as e: print("  Lauf-Ansage:", repr(e)[:120])
            try: self.akku_takt()                         # Akku bei 30 % und 15 %: Momo sagt es selbst
            except Exception as e: print("  Akku:", repr(e)[:120])
            try:
                jetzt = time.monotonic()
                beschaeftigt = self.spricht.is_set() or self.denkt.locked()
                g = SEHEN.SICHT["gesicht"] if SEHEN else None
                person = bool(g and time.time() - g["t"] < 2)
                if self.g.s:                                  # Display noch da? (ping/pong, Antworten zählt Koerper._lesen in self.g.gehoert_t)
                    dp = self.display
                    if getattr(self.g, "gehoert_t", None): dp["pong_t"] = max(dp["pong_t"] or 0.0, self.g.gehoert_t)
                    elif dp["pong_t"] is None and getattr(self.g, "antwortet", False): dp["pong_t"] = jetzt      # hat beim Start geantwortet
                    for schritt in display_takt(dp, jetzt, person or self.mensch_in_der_naehe(),
                                                not beschaeftigt and self.zustand != "schlaeft" and jetzt > self.ruhe_bis and not self.bockig_seit):
                        if schritt == "ping":
                            try: self.g.s.write(b'{"t":"ping"}\n')
                            except Exception: pass
                        elif schritt == "weg":
                            print(f"  Display antwortet nicht mehr (seit {DISPLAY_WEG_S:.0f} s keine Antwort auf ping): Strom, Kabel J12 oder abgestürzt", flush=True)
                            E("info", "Display antwortet nicht mehr")
                        elif schritt == "da":
                            print("  Display antwortet wieder", flush=True); E("info", "Display antwortet wieder")
                            self.k.roh(self.g.zuletzt or "neutral", immer=True)
                        elif schritt in ("sag_aus", "sag_da"):
                            threading.Thread(target=self.sprechen, args=(wahl(S_DISPLAY_AUS if schritt == "sag_aus" else S_DISPLAY_DA),),
                                             kwargs={"auftakt": "ueberrascht" if schritt == "sag_aus" else "freude", "merken": False, "woertlich": True}, daemon=True).start()
                if UNTERBRECHEN_SELBST and UNTERBRECHEN_AN:            # Unterbrechen stellt sich selbst ein
                    ub = self.unterbrechen; sp_ = self.spricht.is_set()
                    if ub["sprach"] and not sp_:
                        r_ = unterbrechen_takt(ub, "antwort")
                        if ub["modus"] == "messen": unterbrechen_merken(ub)      # Zählstand sichern (Neustart)
                        if r_ == "an":
                            print(f"  Unterbrechen: in {UNTERBRECHEN_PROBE} Antworten {ub['probe']} Treffer bei Momos eigener Stimme – ab jetzt an: Wer „Momo“ dazwischenruft, "
                                  f"unterbricht ihn", flush=True); E("info", "Unterbrechen: Probe bestanden, eingeschaltet"); unterbrechen_merken(ub)
                        elif r_ == "weiter":
                            print(f"  Unterbrechen (Messung): in {UNTERBRECHEN_PROBE} Antworten {ub['probe']} Treffer bei Momos eigener Stimme – bleibt aus, misst weiter", flush=True)
                    ub["sprach"] = sp_
                    if ub["offen_t"] and jetzt - ub["offen_t"] > UNTERBRECHEN_FOLGE_S:
                        echt_ = getattr(self, "ruf_echt_t", 0.0) > ub["offen_t"] or self.letzte_mensch > ub["offen_t"] + 0.5; ub["offen_t"] = 0.0
                        if unterbrechen_takt(ub, "echt" if echt_ else "fehl") == "aus":
                            print(f"  Unterbrechen: {UNTERBRECHEN_FEHL_MAX}-mal abgebrochen, ohne dass jemand etwas sagte – Fehlalarm, wieder aus, misst neu", flush=True)
                            E("info", "Unterbrechen: Fehlalarme, wieder aus"); unterbrechen_merken(ub)
                if DAZWISCHEN_AN and UNTERBRECHEN_AN and getattr(hoer, "DAZW", {}).get("det") is not None:     # Dazwischenreden stellt sich selbst ein
                    dz = self.dazw; sp_ = self.spricht.is_set()
                    if dz["sprach"] and not sp_: dz["rede_ende"] = jetzt
                    e_, f_ = dazwischen_pruefen(dz, jetzt, HOER.get("sprache_t", 0.0), sp_)
                    if e_: print(f"  Dazwischenreden (Messung): das war ein echter Einwurf (danach sprach ein Mensch) – zählt nicht als Fehlalarm", flush=True)
                    if f_: print(f"  Dazwischenreden (Messung): Treffer ohne folgenden Satz – zählt als Fehlalarm ({dz['treffer']}. in dieser Probe)", flush=True)
                    if (e_ or f_) and dz["modus"] == "messen": unterbrechen_merken(dz, DAZWISCHEN_DATEI)
                    if dz["sprach"] and not sp_:
                        r_ = unterbrechen_takt(dz, "antwort")
                        if dz["modus"] == "messen": unterbrechen_merken(dz, DAZWISCHEN_DATEI)      # Zählstand sichern (Neustart)
                        if r_ == "an":
                            print(f"  Dazwischenreden: in {UNTERBRECHEN_PROBE} Antworten {dz['probe']} Treffer ohne Grund – ab jetzt an: Wer Momo ins Wort fällt, "
                                  f"unterbricht ihn", flush=True); E("info", "Dazwischenreden: Probe bestanden, eingeschaltet"); unterbrechen_merken(dz, DAZWISCHEN_DATEI)
                        elif r_ == "weiter":
                            print(f"  Dazwischenreden (Messung): in {UNTERBRECHEN_PROBE} Antworten {dz['probe']} Treffer – bleibt aus, misst weiter", flush=True)
                    dz["sprach"] = sp_
                    if dz["offen_t"] and jetzt - dz["offen_t"] > UNTERBRECHEN_FOLGE_S:
                        echt_ = self.letzte_mensch > dz["offen_t"] + 0.5; dz["offen_t"] = 0.0
                        if unterbrechen_takt(dz, "echt" if echt_ else "fehl") == "aus":
                            print(f"  Dazwischenreden: {UNTERBRECHEN_FEHL_MAX}-mal abgebrochen, ohne dass jemand etwas sagte – Fehlalarm, wieder aus, misst neu", flush=True)
                            E("info", "Dazwischenreden: Fehlalarme, wieder aus"); unterbrechen_merken(dz, DAZWISCHEN_DATEI)
                if KOERPER_MELDEN and self.zustand != "schlaeft":      # ihm wird warm / er sieht plötzlich nichts mehr
                    da_ = person or self.mensch_in_der_naehe()
                    frei_ = not beschaeftigt and jetzt > self.ruhe_bis and not self.bockig_seit
                    sag_ = lambda saetze, aus_: threading.Thread(target=self.sprechen, args=(wahl(saetze),), kwargs={"auftakt": aus_, "merken": False, "woertlich": True}, daemon=True).start()
                    if jetzt - self.waerme["mess_t"] >= SCHWITZ_TAKT_S:
                        self.waerme["mess_t"] = jetzt
                        try:
                            import vital as vital_
                            grad_ = max((x["grad"] for x in vital_.waerme()), default=None)
                            w_pi = vital_.waermste(vital_.pi_frisch())         # vom Pi, im Hintergrund geholt (vital.PI)
                            grad_pi = w_pi["grad"] if w_pi else None
                        except Exception: grad_, grad_pi = None, None
                        def warm_(wer_, g_, schritt):
                            ab_ = WAERME_GRENZEN[wer_][0]
                            if schritt == "heiss":
                                print(f"  Wärme {wer_}: {g_:.0f} °C (ab {ab_:.0f} °C schwitzt Momo)", flush=True); E("info", f"{wer_} heiß: {g_:.0f} °C")
                                if not beschaeftigt: self.g.zeige("schwitzt", immer=True)
                            elif schritt == "kuehl": print(f"  Wärme {wer_}: wieder {g_:.0f} °C", flush=True)
                            elif schritt == "sag":       # sagt, welcher Rechner und wie warm, dann einen der Sprüche
                                sag_([zahlen_ausschreiben(S_WARM_WER[wer_].format(g=f"{g_:.0f}")) + " " + x for x in S_SCHWITZT], "schwitzt")
                        for schritt in waerme_takt(self.waerme, grad_, jetzt, da_, frei_):
                            warm_("Jetson", grad_, schritt)
                        for schritt in waerme_takt(self.waerme_pi, grad_pi, jetzt, da_, frei_, *WAERME_GRENZEN["Pi"]):
                            warm_("Pi", grad_pi, schritt)
                    for schritt in dunkel_takt(self.dunkel, SEHEN.SICHT.get("hell") if SEHEN else None, jetzt, da_, frei_):
                        if schritt == "dunkel":
                            print("  Sehen: Bild plötzlich dunkel (Kamera verdeckt oder Licht aus)", flush=True); E("sieht", "Bild plötzlich dunkel")
                            if not beschaeftigt: self.g.zeige("geblendet", immer=True)
                        elif schritt == "hell":
                            print("  Sehen: Bild wieder hell", flush=True)
                            if not beschaeftigt: self.g.zeige("erleichtert", immer=True)
                        elif schritt == "sag_dunkel": sag_(S_DUNKEL, "geblendet")
                        elif schritt == "sag_hell": sag_(S_HELL, "erleichtert")
                self.laune += (0.6 - self.laune) * 0.0005   # Stimmung kehrt langsam zur Mitte zurück
                if self.zustand == "schlaeft":
                    if person: self.regt("gesicht")
                    elif jetzt - aufgefrischt > SCHLAF_AUFFRISCHEN:
                        self.k.roh("schlafend", immer=True); aufgefrischt = jetzt
                    continue
                if time.time() - getattr(self.g, "t", 0) > GESICHT_AUFFRISCHEN:   # Firmware-Eigenleben nicht anspringen lassen
                    self.k.roh(self.g.zuletzt or "neutral", 150, immer=True)
                if beschaeftigt or person: self.aktiv = jetzt     # Person da oder Gespräch: Ruhezeit läuft nicht
                ruhe = jetzt - self.aktiv
                if ruhe > SCHLAF_NACH:
                    self.einschlafen(); aufgefrischt = time.monotonic(); continue
                if ruhe > MUEDE_NACH and not self.muede:
                    self.muede = True; E("zustand", "wird müde"); self.g.zeige("muede", immer=True)
                    self.gesicht_grund = ("muede", "schon länger niemand etwas mit dir gemacht hat", jetzt); continue
                if self.bockig_seit and jetzt - self.bockig_seit > BOCKIG_SCHLAF and not beschaeftigt:
                    print("  Zustand: bockig → schläft ein"); self.bockig_seit, self.schmoll_n = 0.0, 0
                    self.einschlafen(); aufgefrischt = time.monotonic(); continue
                if self.bockig_seit or getattr(self, "schmollt", False): continue      # bockig oder schmollt: keine Reaktionen, kein Leerlauf
                if REAKTIONEN and person and not beschaeftigt and jetzt > self.naechste_reaktion and not self.merken_frage:
                    da_seit = time.time() - SEHEN.SICHT["seit"]
                    unbeachtet = min(jetzt - max(self.letzte, self.gehoert_t), da_seit)
                    if unbeachtet > REAKT_AB:
                        self.naechste_reaktion = jetzt + random.uniform(*REAKT_TAKT)
                        schaut = SEHEN.schaut_an(4.0)
                        # Er hat etwas gefragt und seitdem hat niemand gesprochen. Hat jemand gesprochen und Momo hat es nur
                        # nicht verstanden, ist das kein Grund zu schmollen.
                        offen = getattr(self, "frage_zuletzt", False) and HOER["zuletzt"] < self.letzte
                        # Tom hatte während Momos langer Antwort geantwortet (Dazwischenreden gemessen), Momo hörte es
                        # nicht und schmollte „Hallo? Ich bin auch noch da.“. Hat jemand in seine Antwort hineingeredet, fragt er einmal nach.
                        dt_ = getattr(self, "dazw_t", -1e9)
                        hinein_ = offen and dt_ > self.letzte - 120 and dt_ > getattr(self, "dazw_gefragt_t", -1e9) \
                            and dt_ > HOER.get("sprache_t", -1e9) and jetzt - getattr(self, "dazw_gefragt_t", -1e9) > 60.0
                        if hinein_ and jetzt - self.letzte >= 4.0 and jetzt > max(self.ruhe_bis, self.medien_bis) and not self.musik_an():
                            self.dazw_gefragt_t = jetzt; self.frage_zuletzt = False
                            print("  Reaktion: jemand hat in Momos Antwort hineingeredet, er hat es nicht verstanden – fragt nach statt zu schmollen"); E("leerlauf", "fragt nach")
                            self.ruf_folge, self.ruf_nur, self.ruf_t = max(getattr(self, "ruf_folge", 0), 1), True, time.monotonic()   # Antwort braucht kein „Momo“
                            self.sprechen(wahl(S_UEBERTOENT), auftakt="verlegen", merken=False)
                            self.dazw_gefragt_t = time.monotonic()      # ein Treffer während der Nachfrage selbst löst keine zweite aus
                            offen = False
                        if offen and schmollen_faellig(jetzt - self.letzte) and jetzt - self.letzte < FRAGE_WARTEN + 90 \
                                and jetzt - self.geschmollt > SCHMOLL_PAUSE and jetzt > max(self.ruhe_bis, self.medien_bis) and not getattr(self, "zoegern", None) \
                                and not self.musik_an():                  # spielt er selbst Musik, ist Schweigen kein Grund
                            self.geschmollt = jetzt; self.frage_zuletzt = False; self.schmoll_n += 1
                            self.laune = max(0.0, self.laune - 0.15)      # geknickt: auch der Leerlauf zeigt es
                            self.szene = ("Du hast eben geschmollt und beleidigt weggeschaut, weil dir auf deine Frage niemand geantwortet hat.", jetzt)
                            self.gesicht_grund = ("schmollen", "dir auf deine Frage niemand geantwortet hat", jetzt)
                            print("  Reaktion: schmollt (gefragt, keine Antwort)"); E("leerlauf", "schmollt")
                            self.g.zeige("skeptisch", immer=True); time.sleep(1.5)
                            self.sprechen(wahl(S_SCHMOLL), auftakt="schmollen", merken=False)
                            self.g.zeige("schmollen", immer=True)
                            self.senden({"t": "gaze", "x": random.choice([-0.8, 0.8]), "y": -0.3})     # schaut demonstrativ weg
                        else:
                            beleidigt = schmollt_noch(jetzt, self.geschmollt, self.letzte_mensch)
                            aus = random.choice(REAKT_SCHMOLL if beleidigt else REAKT_BLICK if schaut else REAKT_LANGE if unbeachtet > 180 else REAKT_NEBENBEI)
                            if beleidigt: self.senden({"t": "gaze", "x": random.choice([-0.8, 0.8]), "y": -0.3})      # schaut weiter weg
                            self.g.zeige(aus, immer=True); E("leerlauf", f"Reaktion {aus}")
                            if not schaut and unbeachtet > 180:
                                self.senden({"t": "gaze", "x": random.choice([-0.7, 0.7]), "y": round(random.uniform(-0.3, 0.2), 2)})
                if not person and not beschaeftigt and ruhe > 8 and jetzt > self.naechster_leerlauf:
                    self.naechster_leerlauf = jetzt + random.uniform(12, 25)
                    # Das Gesicht passt zur Laune
                    aus = random.choice(["muede", "gelangweilt"]) if self.muede else random.choice(["traurig", "gelangweilt", "nachdenklich"]) \
                        if self.laune < 0.35 else random.choice(["freude", "verschmitzt", "neugierig", "staunend"]) if self.laune > 0.8 else random.choice(LEERLAUF)
                    self.g.zeige(aus)                          # Antennen spielen über zu_ausdruck
                    self.senden({"t": "gaze", "x": round(random.uniform(-0.7, 0.7), 2), "y": round(random.uniform(-0.3, 0.4), 2)})
                    E("leerlauf", aus)
            except Exception as e:
                print("  leben:", repr(e))

    def gesicht_neu(self):
        """Rückruf aus sehen.py, sofort wenn ein Gesicht auftaucht (vor dem Erkennen): wacht ganz auf."""
        self.regt("gesicht")

    def bewegung(self, x, y):
        """Rückruf aus sehen.py: Bewegung im Bild ohne Gesicht (Blick folgt schon in sehen.py). Weckt nach wiederholten
        Fehlweckungen eine Weile nicht mehr (bewegung_weckt)."""
        jetzt = time.monotonic()
        leer = getattr(self, "bew_leer", [])
        mensch = False
        try:
            si = SEHEN.SICHT if SEHEN is not None else {}
            mensch = bool(si.get("menschen")) and time.time() - (si.get("dinge_t") or 0) < 15
        except Exception: pass
        if self.zustand == "schlaeft" and not bewegung_weckt(leer, jetzt, mensch):
            if not getattr(self, "bew_gemeldet", False):
                self.bew_gemeldet = True
                print(f"  Bewegung weckt Momo vorerst nicht ({len(leer)} Fehlweckungen in {BEW_FENSTER / 60:.0f} min, "
                      f"wieder ab {BEW_PAUSE / 60:.0f} min nach der letzten; Gesicht, Stimme und Berührung wecken weiter)", flush=True)
            return
        self.bew_gemeldet = False
        if self.regt("bewegung", ganz=False): self.bew_geweckt = True

    def beruehrt(self, m):
        """Touch vom Gesicht. Die Firmware reagiert sofort selbst (Blinzeln, Kichern, Verliebt); Momo setzt Antennen
        und Stimme im selben Augenblick dazu (feste Sätze aus dem Speicher, ohne Rechnen)."""
        if getattr(self, "geht_aus", False): return
        art = m.get("gesture", "")
        jetzt = time.monotonic()
        with _BERUEHR_L:
            self.beruehr_zeiten = [t for t in getattr(self, "beruehr_zeiten", []) if jetzt - t <= 600.0] + [jetzt]
            mensch = bool(SEHEN and SEHEN.schaut_her(max_alter=60.0, min_groesse=0.0))
            gilt, self.beruehr_stumm_bis, meldung = beruehrung_pruefen(self.beruehr_zeiten, jetzt, mensch, getattr(self, "beruehr_stumm_bis", 0.0), BERUEHRUNG)
            reden = gilt and jetzt - getattr(self, "beruehr_gesagt", -1e9) >= BERUEHR_SAGEN
            if reden: self.beruehr_gesagt = jetzt
        messen("beruehrung", geste=art, gilt=gilt)
        if meldung: print("  " + meldung, flush=True); E("info", meldung)
        if not gilt: return
        E("beruehrt", art)
        geweckt = self.regt("beruehrung")
        frei = reden and not (self.spricht.is_set() or self.denkt.locked())
        def geste(n):
            if self.ant: threading.Thread(target=self.ant.geste, args=(n, True), daemon=True).start()
        def sag(liste):
            if self.stimme and frei: threading.Thread(target=self.stimme.sag, args=(random.choice(liste),), daemon=True).start()
        if art == "stroke":
            self.laune = min(1.0, self.laune + 0.15); geste("Verliebt"); sag(BERUEHRT["stroke"])
        elif art == "double_tap":
            self.laune = min(1.0, self.laune + 0.05); geste("Freuen"); sag(BERUEHRT["double_tap"])
        elif art == "tap":
            if geweckt: sag(BERUEHRT["wach"])
            else: geste("Zwinkern")

    def fernsehen_merken(self):
        """Wertet die mitgehörten Sätze aus Fernseher/Video aus und legt Wichtiges mit Datum und Uhrzeit im Wiki ab.
        → Zahl der Einträge."""
        if self.gast or not TV_MERKEN or not self.tv: self.tv = []; return 0
        saetze, self.tv, self.tv_t = self.tv, [], time.monotonic()
        von, bis = saetze[0][0], saetze[-1][0]
        text = "\n".join(t for _, t in saetze)[-3000:]
        with self.denkt:
            r = chat_json([{"role": "system", "content": TV_SYSTEM}, {"role": "user", "content": text}], LERN_SCHEMA, max_tokens=400)
        import wiki
        gesagt, n = wiki_kern(text), 0
        bild_ = [t.startswith("[Bild im Fernseher") for _, t in saetze]              # er hat dabei auch hingesehen (Momo.zuschauen)
        wie_ = "gesehen" if all(bild_) else "gehört und gesehen" if any(bild_) else "gehört"
        wann = time.strftime("%d.%m.%Y", time.localtime(von)) + " gegen " + time.strftime("%H:%M", time.localtime(von)) + " Uhr"
        for e in (r.get("eintraege") or [])[:5]:
            thema, satz = str(e.get("thema", "")).strip(), str(e.get("text", "")).strip()
            if not thema or len(satz) < 12: continue
            belegt = [w for w in wiki._woerter(satz) if wiki._kern(w)[:5] in gesagt]
            fremd = sum(1 for _, t in saetze if VI_ZEICHEN_TV.search(t)) > len(saetze) / 2     # überwiegend vietnamesisch gehört
            if len(belegt) < 2 and not fremd: continue           # nur was wirklich gehört wurde (zwei Inhaltswörter);
                                                                 # bei fremdsprachigen Sätzen geht dieser Wortvergleich nicht
            if self.mem.wiki.lernen(thema, f"Am {wann} im Fernsehen (Fernseher oder Video) {wie_}: {satz}",
                                    art="ereignis" if e.get("art") == "ereignis" else "wissen", von="Fernsehen", sicher=0.6):
                n += 1; print(f"  Fernsehen gemerkt ({wann}): {thema}: {satz}"); E("merken", f"Fernsehen: {thema}: {satz}")
        print(f"Wiki: {n} Einträge aus {len(saetze)} mitgehörten Sätzen (Fernseher/Video, {time.strftime('%H:%M', time.localtime(von))}–{time.strftime('%H:%M', time.localtime(bis))})")
        return n

    def fremd_wechsel_erlaubt(self):
        """Darf Momo von selbst in eine fremde Sprache wechseln? Nur, wenn kein Bekannter spricht (Stimme erkannt) oder nah vor ihm steht.
        („Sprich Englisch“); Gäste dürfen ihn weiter in ihrer Sprache ansprechen."""
        if STIMMEN and time.time() - self.stimme_person[2] < 4 and self.stimme_person[0]: return False
        if SEHEN is not None and hasattr(SEHEN, "bekannt_nah") and SEHEN.bekannt_nah(30.0): return False
        return True

    def sprache_pause(self):
        """Nach SPRACHE_FEST_DAUER ohne Gespräch redet und hört Momo wieder Deutsch. Das Gespräch ging 06:47 auf Englisch
        noch zuerst Englisch. Unterricht und Dolmetschen behalten ihre Sprache."""
        if getattr(self, "lektion", None) or getattr(self, "dolmetsch", None): return
        if self.rede_sprache != "de" or getattr(hoer, "AKTIV", "de") != "de":
            print(f"  Sprache: {SPRACHE_FEST_DAUER // 60} min kein Gespräch, zurück zu Deutsch (war {self.rede_sprache})", flush=True)
        self.rede_sprache, self.sprache_fest = "de", False
        if hasattr(hoer, "AKTIV"): hoer.AKTIV = "de"

    def von_sich_aus(self):
        """Momo redet ungefragt: Person vor der Kamera, eine Weile still → er fragt etwas, um zu lernen."""
        while True:
            time.sleep(2)
            try: modell_nachziehen()                         # Server länger weg: Rede-Modell laden (S-V2)
            except Exception as e: print("  Gehirn nachziehen:", repr(e)[:100])
            if time.monotonic() - self.letzte > SPRACHE_FEST_DAUER: self.sprache_pause()
            if not SEHEN or self.zustand == "schlaeft" or self.spricht.is_set() or self.denkt.locked(): continue
            try:
                if self.gesten_antwort(): continue           # Nicken, Kopfschütteln, Daumen auf eine offene Ja/Nein-Frage (O-7)
            except Exception as e: print("  Geste:", repr(e)[:120])
            g = SEHEN.SICHT["gesicht"]
            da_seit = time.time() - SEHEN.SICHT["seit"] if g else 0
            still = time.monotonic() - max(self.letzte, HOER["zuletzt"])
            if self.tv and time.monotonic() - self.tv_t > TV_PAUSE and time.monotonic() - self.letzte > 30 \
                    and (len(self.tv) >= TV_MIN or (len(self.tv) >= 4 and time.time() - self.tv[0][0] > TV_ALTER)):
                try: self.fernsehen_merken()
                except Exception as e: self.tv_t = time.monotonic(); print("  Fernsehen merken:", repr(e)[:120])
                continue
            if still > LERN_PAUSE and time.monotonic() - self.lern_versuch > 60 and time.monotonic() - self.gehoert_t > LERN_PAUSE \
                    and (any(id(m) not in self.gelernt for m in self.verlauf) or len(self.mitgehoert) >= 3):
                self.lern_versuch = time.monotonic()           # höchstens ein Versuch je Minute (falls das Gehirn gerade nicht kann)
                try: self.lernen("Gesprächspause")
                except Exception as e: print("  Lernen:", repr(e)[:120])
            # Beim Zuschauen etwas nicht verstanden: nachfragen und es sich erklären lassen. Nur wenn der Mensch
            # nah ist, herschaut, 15 s still war und auf die letzte eigene Äußerung geantwortet hat; höchstens alle ZUSCHAU_FRAGE_PAUSE.
            if getattr(self, "tier_gesehen", None) and still > 10 and not getattr(self, "schmollt", False) and time.monotonic() > self.ruhe_bis and not getattr(self, "lektion", None):
                try:
                    if self.tier_gruessen(): continue
                except Exception as e: print("  Tier grüßen:", repr(e)[:100])
            zf = getattr(self, "zs_frage", None)
            if zf and time.monotonic() - zf["t"] > ZUSCHAU_GILT_S: self.zs_frage = zf = None
            if zf and g and still > 15 and self.ungefragt < 1 and not self.merken_frage and time.monotonic() > max(self.ruhe_bis, self.medien_bis) \
                    and time.monotonic() - getattr(self, "zs_frage_t", -1e9) > ZUSCHAU_FRAGE_PAUSE and SEHEN.schaut_her(min_groesse=VOR_IHM) and SEHEN.schaut_an(5.0):
                self.zs_frage, self.zs_frage_t = None, time.monotonic(); self.ungefragt += 1
                print(f"  Momo fragt nach (beim Zuschauen nicht verstanden): {zf['thema']}", flush=True); E("info", "Momo fragt nach, was er beim Zuschauen nicht verstanden hat")
                try:
                    self.antworten(f"(Du schaust gerade zu: „{zf['geschehen']}“ Du verstehst nicht, was da gemacht wird oder wozu. Frag den Menschen in einem "
                                   "kurzen, freundlichen Satz danach. Rate nicht, was es ist.)", intern=True, auftakt="verwirrt")
                except Exception as e: print("  Nachfragen:", repr(e)[:120])
                continue
            # Nicht aufdrängen: erst nach
            # 90 s Stille, höchstens eine eigene Äußerung in EIGEN_PAUSE, und keine zweite, solange niemand geantwortet hat.
            # „Welche Musik hörst du gern?“ mitten in Toms Arbeit (Gesicht 4–12 % breit, er sah nicht hin).
            # Eigene Fragen nur, wenn die Person nah ist und Momo ansieht.
            # „Welche Musik hörst du gern?“ an jemanden, der gerade erst ins Bild kam (Name eben zurückgenommen), 4 s
            # später die Begrüßung. Eigene Fragen nur an einen erkannten Menschen, der bei diesem Auftauchen schon begrüßt ist (oder bis
            # 10 min davor, dann begrüßt `begegnung` nicht neu); wer unbekannt ist, den fragt `begegnung` nach dem Namen.
            p_ = SEHEN.SICHT.get("person") if g else None
            gr_ = getattr(self, "gegruesst", {}).get(p_, 0) if p_ not in (None, "?") else 0
            begruesst_ = gr_ > 0 and gr_ >= SEHEN.SICHT.get("seit", 0) - 600
            if g and da_seit > 6 and still > 90 and begruesst_ and self.ungefragt < 1 and not self.merken_frage and time.monotonic() > max(self.ruhe_bis, self.medien_bis) \
                    and time.monotonic() - self.eigen_t > EIGEN_PAUSE and SEHEN.schaut_her(min_groesse=NAH_GENUG) and SEHEN.schaut_an(5.0):
                self.eigen_t = time.monotonic()
                E("info", "Momo sagt von sich aus etwas")
                try:
                    p = SEHEN.SICHT.get("person")
                    w = self.mem.wiki
                    thema = w.luecke(p, [(t, sw) for t, sw, _ in LERNFRAGEN]) if p not in (None, "?") and not self.gast else None
                    neues = None if self.gast else w.etwas_neues([p] if p not in (None, "?") else [])
                    pl_, ziel_, art_ = None, p, "mensch"         # 0. Lücke im Personenprofil (Alter, er/sie), auch bei vorgestellten Tieren
                    if PROFIL and profil and p not in (None, "?") and not self.gast:
                        pl_ = PROFIL.luecke(p)
                        if not pl_:
                            for t_ in tiere_bekannt(w):
                                if PROFIL.luecke(t_, art="tier"): pl_, ziel_, art_ = PROFIL.luecke(t_, art="tier"), t_, "tier"; break
                    if pl_:
                        self.ungefragt += 1
                        PROFIL.gefragt(ziel_, pl_); self.gespraechspartner = p
                        self.dialog = {"art": "profil", "name": ziel_, "feld": pl_, "tierart": art_, "t": time.monotonic()}
                        print(f"  Momo fragt nach: {pl_} ({ziel_})")
                        self.sprechen(profil.frage(ziel_, pl_, art=art_), auftakt="neugierig")
                    elif thema and (self.ungefragt % 2 == 0 or not neues or not EIGEN_FREI):       # 1. gezielt fragen, was er noch nicht weiß
                        self.ungefragt += 1
                        w.gefragt(p, thema); self.gespraechspartner = p
                        print(f"  Momo fragt nach: {thema} ({p})")
                        self.sprechen(next(f for t, _, f in LERNFRAGEN if t == thema), auftakt="neugierig")
                    elif neues and EIGEN_FREI:                                  # 2. an etwas Gelerntes anknüpfen, das er selten erwähnt hat
                        w.erwaehnt([neues["id"]])
                        self.antworten(f"(Es ist gerade still. Sag von dir aus ein, zwei Sätze, die an das hier anknüpfen, was du weißt: "
                                       f"„{neues['text']}“ Stell dazu eine kurze Frage. Sag nichts, was du heute schon gesagt hast.)", intern=True, auftakt="neugierig")
                    else:
                        self.ungefragt += 1
                        try: schon_ = w.schon_gefragt(p) if p not in (None, "?") and not self.gast else set()
                        except Exception: schon_ = set()
                        frei = [x for x in S_VON_SICH if x not in self.gesagt and f"eigene: {x}" not in schon_]
                        if not frei: frei = [x for x in S_VON_SICH if x not in S_VON_SICH_EINMAL and f"eigene: {x}" not in schon_] or \
                                            [x for x in S_VON_SICH if x not in S_VON_SICH_EINMAL]
                        satz = random.choice(frei); self.gesagt.append(satz)
                        if satz in S_VON_SICH_EINMAL and p not in (None, "?") and not self.gast:
                            try: w.gefragt(p, f"eigene: {satz}")
                            except Exception as e: print("  eigene Frage merken:", repr(e)[:80])
                        self.sprechen(satz, auftakt="neugierig")
                except Exception as e:
                    print("  von sich aus:", e)


HOER = {"zuletzt": 0.0}                    # wann zuletzt jemand gesprochen hat


def main():
    global SEHEN, STIMMEN, VAD, EREIGNIS
    ap = argparse.ArgumentParser()
    ap.add_argument("--text")
    ap.add_argument("--ohne-stimme", action="store_true")
    ap.add_argument("--langsam", action="store_true", help="Stimme ohne faster-qwen3-tts (zum Vergleich)")
    ap.add_argument("--gast", action="store_true")
    ap.add_argument("--still", action="store_true", help="beim Start nichts sagen")
    ap.add_argument("--immer", action="store_true", help="ohne Weckwort „Momo“")
    ap.add_argument("--schwelle", type=float, default=-42.0)
    ap.add_argument("--ohne-blick", action="store_true", help="keine Live-Ansicht im Browser")
    ap.add_argument("--ohne-sehen", action="store_true", help="keine Gesichtserkennung/Blick")
    ap.add_argument("--port", type=int, default=8080, help="Port der Live-Ansicht")
    a = ap.parse_args()

    global BLICK
    n_llm, suche = wissen.laden()
    if wissen.eigenes():
        print(f"Momo spricht über das große Gehirn {wissen.eigenes().get('NAME')} ({wissen.eigenes()['MODELL']}, eigener Server); "
              f"ohne Antwort in {FERN_START:.0f} s übernimmt das lokale Gehirn" if FERN_MODUS == "alles" else f"Großes Gehirn auf eigenem Server: MOMO_FERN={FERN_MODUS}")
    print(f"Großes Gehirn: {', '.join(q.get('NAME', '?') + ' (' + q['MODELL'] + ')' for q in wissen.LLMS) or 'keins'}; "
          f"Internetsuche: {'an (' + wissen.SUCHE.get('TYP', 'searxng') + ')' if suche else 'aus'}"
          + ("" if n_llm or suche else "  – alles läuft lokal (grosshirn_einrichten.sh richtet es ein)"))
    if not a.ohne_blick:
        try:
            import momo_blick
            momo_blick.starten(a.port); BLICK = momo_blick
            print(f"Live-Ansicht: http://<Tailscale-Adresse des Jetson>:{a.port}  (was Momo sieht und denkt)")
        except Exception as e:
            print("Live-Ansicht nicht gestartet:", e)
    try:                                              # Wächter über WLAN, Internet, Tunnel und großes Gehirn (verbindung.py)
        import verbindung
        verbindung.melden[0] = E
        verbindung.starten(lambda: wissen.eigene())
    except Exception as e:
        print("Verbindungs-Wächter nicht gestartet:", e)
    server = []
    koerper = momo = None
    import signal                                     # systemd stoppt mit SIGTERM (Stopp, Neustart, Update, Herunterfahren): ohne das
    beenden_ = {"sigterm": False}                      # endet Python sofort, ohne finally, und das Display bliebe hell
    def _beenden(*_): beenden_["sigterm"] = True; raise SystemExit(0)
    try: signal.signal(signal.SIGTERM, _beenden)
    except ValueError: pass                           # nicht im Hauptfaden (Prüfungen)
    try:
        # Reihenfolge: Qwen3 → Whisper → Stimme. Vor jedem großen Laden den Datei-Zwischenspeicher freigeben:
        # cudaMalloc für Qwen3 (2,4 GB) schlug fehl, obwohl genug „available“ war – der Speicher steckte im
        # Seiten-Cache der eben gelesenen Modelldateien, und NvMap bekommt ihn nicht schnell genug zurück.
        koerper = Koerper()                           # Gesicht + Antennen zuerst (CPU), zeigen den Startfortschritt
        koerper.schritt("start", "Gehirn lädt")
        speicher = {"ram_gesamt": ram_gesamt()}
        print(f"Modul: {speicher['ram_gesamt']} MB Arbeitsspeicher → {'16-GB-Einstellungen (Rede-Modell bis 32k Kontext, Seh-Modell 8k)' if GROSS else 'Sparbetrieb für 8 GB'}")
        cache_frei(); speicher["vor_laden"] = frei(); print(f"Speicher frei vor dem Laden: {speicher['vor_laden']} MB")
        # Stimme zuerst (wie am 10.11., als er sprach): PyTorch braucht beim Laden kurz viel zusammenhängenden Speicher.
        momo = Momo(a, koerper)
        wortliste_setzen()                               # gelernte Schreibweisen als Wortliste an Whisper
        global MOMO; MOMO = momo
        if BLICK is not None and hasattr(BLICK, "STILL"): BLICK.STILL[0] = bool(momo.gast)      # Gäste-Modus: kein Wortlaut in Journal und Live-Ansicht
        try:
            if globals().get("einstellungen") and globals()["einstellungen"].wert("vorfuehr", False): momo.vorfuehr_setzen(True, merken=False)      # der Vorführ-Modus bleibt über den Neustart an
        except Exception as e: print("  Vorführ-Modus:", repr(e)[:80])
        speicher["nach_stimme"] = frei(); print(f"Speicher frei nach Stimme: {speicher['nach_stimme']} MB")
        speicher["ausgelagert_1"] = auslagern("nach der Stimme")
        if momo.stimme: koerper.schritt("stimme", "Stimme bereit")
        elif not a.ohne_stimme: koerper.schritt("fehler", "Stimme passt nicht in den Speicher")
        if BLICK:                                     # Konsole in der Live-Ansicht: schreiben statt sprechen, Recherche
            def konsole(text, art, quelle="Konsole"):
                if art == "stumm":                          # Schalter „Stumm-Modus“ der Live-Ansicht
                    momo.stumm_setzen(text == "an", "Schalter im Dashboard"); return
                if art == "musik":                          # Tasten der Musik-Zeile: zurück, Stopp, weiter (wie die Sprachbefehle)
                    if musik is None: return
                    b_ = {"stopp": "aus"}.get(text, text)
                    print(f"  Musik-Taste im Dashboard: {b_}"); satz, _ = momo.musik_tun(b_); E("info", f"Musik-Taste: {satz}"); return
                print(f"Du ({quelle}{', Stumm-Modus' if momo.stumm_modus else ''}): {text}")
                if momo.ruhe_bis and not AUS.search(text):          # getippt, vom Handy oder Controller: das ist immer an ihn, also wieder an
                    if momo.ruhe_bis == float("inf"): E("zustand", "hört zu")
                    momo.ruhe_bis = 0.0
                momo.tiefschlaf = False if not AUS.search(text) else momo.tiefschlaf
                momo.regt("ansprache" if quelle != "Konsole" else "konsole"); E("sagt", f"({quelle}) {text}")
                m_ = STIMME_LERNEN_VON.search(text) if quelle == "Konsole" and art != "recherche" else None       # nur getippt: „lern die Stimme von Tom“
                if m_: momo.stimme_lernen_getippt(m_.group(1)); return
                if art == "recherche":                      # Knopf „Recherche“ der Live-Ansicht: immer suchen, dann erzählen
                    if momo.recherche(momo.such_folge(such_anfrage("such " + text) or text, text) or text, text, gruendlich=True): momo.antworten(text)
                else:
                    # Getippter Text: Sprache an den Buchstaben erkennen (so lässt sich Vietnamesisch ohne Sprechen prüfen)
                    import stimme_vi
                    momo.sprache = "vi" if stimme_vi.ist_vietnamesisch(text) else "de"
                    if momo.sprache == "vi" and momo.stimme is not None and getattr(momo.stimme, "vi", None): momo.stimme.vi.vorwaermen()
                    momo.hoere(text)
            BLICK.EINGABE = konsole
            def vom_handy(roh, typ=""):
                """Spracheingabe aus der Live-Ansicht: Aufnahme des Browsers (webm/opus, mp4/aac, wav) → 16 kHz mono (ffmpeg) →
                derselbe Whisper wie beim Mikrofon → weiter wie getippter Text. → (text, fehler). Die Aufnahme wird nicht gespeichert."""
                import tempfile
                with tempfile.NamedTemporaryFile(suffix=".aufnahme") as f:
                    f.write(roh); f.flush()
                    try: p = subprocess.run([(musik.ffmpeg_wahl()[0] if musik is not None else None) or "ffmpeg", "-v", "error", "-i", f.name, "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"], capture_output=True, timeout=25)
                    except FileNotFoundError: return "", "Auf Momo fehlt ffmpeg (momo_update.sh --voll installiert es)."
                    except subprocess.TimeoutExpired: return "", "Die Aufnahme ließ sich nicht umwandeln."
                if p.returncode or len(p.stdout) < 16000 * 2 * 0.4: return "", "Die Aufnahme ließ sich nicht lesen oder war zu kurz."
                try: text = hoer._anfrage(p.stdout, getattr(momo, "sprache", "de") or "de", still=True)
                except Exception as e: return "", f"Verstehen ging gerade nicht ({type(e).__name__})."
                text = hoer.RUF.sub("Momo", text).strip()
                if len(text) < 2: return "", "Ich habe nichts verstanden."
                threading.Thread(target=konsole, args=(text[:500], "sagen", "Handy"), daemon=True).start()
                return text, ""
            BLICK.SPRACHE = vom_handy
            BLICK.MUSIK_LAEUFT = lambda: bool(momo.musik and momo.musik.laeuft)
            BLICK.MUSIK_STAND = lambda: momo.musik.stand() if momo.musik and momo.musik.laeuft else None
            BLICK.ALLTAG = lambda: momo.alltag.kurz() if momo.alltag else {"fehlt": True}
            BLICK.IST_AUS = lambda: momo.ruhe_bis == float("inf")
            BLICK.STOERUNGEN = momo.stoerungen             # Ton-Störung und fehlendes Musik-Programm in die Zeile oben auf jeder Seite (S-N3)
            BLICK.MERKEN_FRAGE = lambda: momo.merken_frage[0] if momo.merken_frage and time.time() - momo.merken_frage[1] < 90 else None
            try:                                          # Xbox-Controller: jede Taste belegbar (Einstellungen „belegung“), LT/RT kippen als Vorgabe die Antennen wie im Original
                import controller
                controller.einstellen(einstellungen.wert("belegung", {}), einstellungen.wert("nummern", {}))
                einstellungen.HAKEN["belegung"] = lambda v: controller.einstellen(belegung=v)
                einstellungen.HAKEN["nummern"] = lambda v: controller.einstellen(nummern=v)
                controller.AKTION = lambda satz: konsole(satz, "sagen", "Controller")
                controller.MUSIK = lambda taste: konsole(taste, "musik", "Controller")
                controller.GESTE = lambda name: momo.ant.geste(name, True) if getattr(momo, "ant", None) else None
                # wie A im Original (Pause und weiter): schläft er oder ist er aus, wacht er auf; sonst legt er sich schlafen
                controller.PAUSE_TASTE = lambda: konsole("Hallo Momo" if (momo.zustand == "schlaeft" or momo.tiefschlaf or momo.ruhe_bis) else "Momo, geh schlafen", "sagen", "Controller")
                def _antennen(l, r):
                    a = getattr(momo, "ant", None)
                    if a is None: return
                    if l is None: a.haltung(*a.ruhe)
                    else: a.haltung(l, r, dauer=0.1)
                controller.ANTENNEN = _antennen
                controller.starten()
            except Exception as _e:
                print("Controller: aus –", repr(_e)[:100])
            try:                                          # Standort von selbst, wenn er in den Einstellungen leer ist
                import internet
                internet.ORT_HAKEN = standort_selbst
            except Exception as _e:
                print("Internet-Auskunft: aus –", repr(_e)[:100])
            BLICK.WIKI = momo.mem.wiki                    # Seite „Gedächtnis“: Wiki als Netz und Liste
        threading.Thread(target=momo.dinge_merken, daemon=True).start()
        threading.Thread(target=momo.raum_ansehen, daemon=True).start()
        if momo.musik is not None: threading.Thread(target=musik_blick_faden, args=(momo,), daemon=True).start()
        threading.Thread(target=raum_musik_faden, args=(momo,), daemon=True).start()
        try:
            n_ent = entstehung_lernen(momo.mem.wiki)
            if n_ent: print(f"  Gedächtnis: {n_ent} Einträge dazu, wie Momo entstanden ist (momo_entstehung.md)", flush=True)
        except Exception as e_: print("  Entstehung:", repr(e_)[:100])
        threading.Thread(target=momo.zuschauen, daemon=True).start()
        threading.Thread(target=momo.geraeusch_faden, daemon=True).start()
        threading.Thread(target=sicherungs_faden, daemon=True).start()
        if momo.stimme is not None and getattr(momo.stimme, "vi", None) is not None:     # vietnamesische Stimme einmalig einrichten
            threading.Timer(120, momo.stimme.vi.einrichten).start()
        # Gehirn: Qwen3-4B, wenn es mit Reserve passt; sonst 1.7B
        klein_da = os.path.exists(LLM_KLEIN)
        modell = LLM
        cache_frei()
        if klein_da and not GROSS and frei() < BEDARF_4B + (0 if a.text else BEDARF_WHISPER):
            print(f"Qwen3-4B passt nicht ({frei()} MB frei, braucht mit Whisper ≈ {BEDARF_4B + BEDARF_WHISPER} MB) → Qwen3-1.7B")
            llama = False
        else:
            llama = False
            BILD["da"] = os.path.exists(LLM_BILD) and os.path.exists(LLM_BILD_AUGE) and GEHIRN_MODUS != "text"
            if BILD["da"] and GEHIRN_MODUS == "wechsel" and BILD_BLEIBT and not GROSS and not a.gast and server_erreichbar() \
                    and frei() >= BEDARF_BILD + (0 if a.text else BEDARF_WHISPER):
                llama = llama_starten(LLM_BILD, pflicht=False)       # S-V2: das Rede-Modell braucht nur der Betrieb ohne Server
                if llama is not False:
                    modell = LLM_BILD; BILD["an"] = True
                    print("  Gehirn: großes Gehirn erreichbar – gleich das Seh-Modell geladen; das Rede-Modell kommt erst, wenn der Server fehlt")
                else: cache_frei()
            if llama is False and BILD["da"] and GEHIRN_MODUS == "bild":
                if GROSS or frei() >= BEDARF_BILD + (0 if a.text else BEDARF_WHISPER):
                    llama = llama_starten(LLM_BILD, pflicht=False)
                    if llama is not False: modell = LLM_BILD; BILD["an"] = True
                    else: print("Bild-Gehirn startet nicht → Qwen3-4B ohne Bildverstehen"); cache_frei()
                else:
                    print(f"Bild-Gehirn passt nicht ({frei()} MB frei, braucht mit Whisper ≈ {BEDARF_BILD + BEDARF_WHISPER} MB) → Qwen3-4B ohne Bildverstehen")
            if llama is False:
                rede = LLM
                if rede == LLM_GEMMA and not GROSS and frei() < BEDARF_4B + BEDARF_GEMMA_MEHR + (0 if a.text else BEDARF_WHISPER):
                    print(f"Gemma 4 E2B passt nicht ({frei()} MB frei) → Qwen3-4B"); rede = LLM_QWEN
                if rede == LLM_GEMMA:
                    llama = llama_starten(LLM_GEMMA, pflicht=False)
                    if llama is False: print("Gemma 4 E2B startet nicht → Qwen3-4B"); cache_frei(); rede = LLM_QWEN
                    else: modell = LLM_GEMMA
                if rede != LLM_GEMMA:
                    globals()["LLM"] = modell = LLM_QWEN
                    llama = llama_starten(LLM_QWEN, pflicht=not klein_da)
                    if llama is False: print("Qwen3-4B passt nicht → Qwen3-1.7B")
        if llama is False:
            modell = LLM_KLEIN; cache_frei(); llama = llama_starten(LLM_KLEIN)
        server.append(llama)
        print(f"{'Gehirn auf dem Jetson' if modell == LLM_BILD and GEHIRN_MODUS == 'wechsel' else 'Rede-Gehirn'}: {os.path.basename(modell)}")
        speicher["nach_qwen3"] = frei(); print(f"Speicher frei nach dem Gehirn: {speicher['nach_qwen3']} MB"
                                               + ("  (Bild-Gehirn Qwen3-VL-4B: versteht das Kamerabild)" if BILD["an"] else ""))
        GEHIRN["p"], GEHIRN["modell"] = llama, modell
        if BILD["da"] and not BILD["an"]: print("  Gehirn: zum Hinsehen lädt Momo kurz Qwen3-VL-4B (Wechsel-Betrieb)")
        wechsel_ = BILD["da"] and GEHIRN_MODUS == "wechsel"      # auch wenn er mit dem Seh-Modell startet: beide Modelle werden gebraucht
        try: open("/opt/momo/modelle/gehirn_aktiv.txt", "w").write(os.path.basename(LLM if wechsel_ else modell) + ("\nwechsel\n" if wechsel_ or (BILD["da"] and not BILD["an"]) else "\n"))   # für modelle_aufraeumen.sh
        except OSError: pass
        koerper.schritt("gehirn", "Qwen3 bereit")

        def kleiner(grund):                            # 4B beenden, 1.7B starten
            nonlocal llama, modell
            print(f"{grund} → Qwen3-1.7B statt 4B (bis zum 16-GB-Modul)"); E("info", f"{grund}: kleineres Gehirn")
            if llama:
                llama.terminate()
                try: llama.wait(15)
                except subprocess.TimeoutExpired: llama.kill()
                if llama in server: server.remove(llama)
            subprocess.run(["pkill", "-f", "llama-server"], capture_output=True)
            modell = LLM_KLEIN; BILD["an"] = BILD["da"] = ZWEI["an"] = False; cache_frei(); llama = llama_starten(LLM_KLEIN); server.append(llama)
            GEHIRN["p"], GEHIRN["modell"] = llama, modell
        karte = None
        if not a.text:
            karte = hoer.respeaker_karte()
            if not karte: koerper.schritt("fehler", "ReSpeaker fehlt"); sys.exit("ReSpeaker nicht gefunden")
            lautstaerke_max(karte)

            def gehirn_kleiner():
                if modell == LLM and klein_da:
                    kleiner("Whisper startet nicht"); return True
                return False
            p, a.ohne_ohren = ohren_laden(momo, a, gehirn_kleiner)
            if p: server.append(p)
            speicher["nach_whisper"] = frei(); print(f"Speicher frei nach Whisper: {speicher['nach_whisper']} MB")
            if modell == LLM and klein_da and not GROSS and speicher["nach_whisper"] < RESERVE_MB:
                kleiner(f"Nur {speicher['nach_whisper']} MB Reserve (< {RESERVE_MB} MB)")
                speicher["nach_wechsel"] = frei(); print(f"Speicher frei nach dem Wechsel: {speicher['nach_wechsel']} MB")
            if a.ohne_ohren: koerper.schritt("fehler", "Ohren passen nicht in den Speicher")
            else: koerper.schritt("ohren", "Whisper bereit")
        p2 = zweites_gehirn(frei())                    # 16-GB-Modul: Seh-Modell zusätzlich laden, nach Gehirn und Ohren
        if p2: server.append(p2)
        speicher["gehirn"] = os.path.basename(modell)
        print(f"Gehirn: {speicher['gehirn']}")
        if not a.ohne_sehen:
            try:
                import sehen, kamera_live
                if not BLICK: threading.Thread(target=kamera_live.lesen, args=("/dev/video0", "1280", "720"), daemon=True).start()
                sehen.starten(momo.senden, E, momo.begegnung, gast=a.gast, neu=momo.gesicht_neu, bewegung=momo.bewegung, weitere=momo.begegnung_weitere)
                SEHEN = sehen; sehen.SCHIRM_FRAGE = schirm_frage
                sehen.SPRICHT = momo.spricht           # während Momo spricht, ruht die Gegenstands-Suche (CPU für die Stimme)
                sehen.BESCHAEFTIGT = momo.denkt.locked  # … und während er die Antwort rechnet
                if getattr(koerper, "hals", None):     # Kopf folgt dem Gesicht (nicht im Schlaf); eigene Kopfbewegung ist keine Bewegung im Bild
                    import hals as hals_
                    sehen.EIGEN_BEWEGUNG = koerper.hals.bewegt
                    koerper.hals.starten(lambda: hals_.gesicht_aus_sicht(sehen.SICHT), lambda: momo.zustand != "schlaeft")
                    print("Hals: Kopf folgt dem Gesicht", flush=True)
                M("Gesichter finden und wiedererkennen", "YuNet + SFace (OpenCV)", "Jetson", zaehlen=False)
                M("Gegenstände erkennen", "YOLOX-S", "Jetson", zaehlen=False)
                print("Sehen: Gesichter finden, Blick folgt, Bewegung, Menschen wiedererkennen" + (" (aus: Gäste-Modus)" if a.gast else ""))
                koerper.schritt("augen", "Sehen bereit")
            except Exception as e:
                print("Sehen nicht gestartet:", e)
        try:                                          # Gesten (Kopf, Arme, Antennen, Gesicht) per Sprache, Dashboard, Controller und Gehirn
            import gestik_anschluss
            gestik_anschluss.einrichten(koerper, wach=lambda: momo.zustand != "schlaeft" and not momo.tiefschlaf, ereignis=E,
                                        werkzeuge_fern=WERKZEUGE_FERN, controller=sys.modules.get("controller"), blick=BLICK)
        except Exception as e:
            print("Gesten nicht eingerichtet:", repr(e)[:120], flush=True)
        if not a.gast and not a.text:                 # Stimme wiedererkennen (CPU, parallel zu Whisper)
            try:
                import stimmerkennung
                if hasattr(stimmerkennung, "modell_waehlen") and globals().get("einstellungen") is not None:
                    stimmerkennung.modell_waehlen(str(globals()["einstellungen"].wert("stimm_modell", "resnet34")))
                if stimmerkennung.laden():
                    STIMMEN = stimmerkennung
                    print(f"Stimmerkennung: kenne {len({n for n, _ in stimmerkennung._BEKANNT})} Stimmen")
                    for z_ in stimmerkennung.stand(): print("  Stimmen: " + z_)      # zeigt, ob Abdrücke vermischt sind
            except Exception as e:
                print("Stimmerkennung nicht gestartet:", e)
        if not a.text:                                # Sprache von Geräuschen trennen, bevor Whisper rät
            try:
                import vad
                if vad.laden(): VAD = vad; print("Sprach-Erkennung vor Whisper: an (Silero VAD) – Geräusche werden überhört")
                else: print("!! Sprach-Erkennung vor Whisper: AUS (Modell fehlt, dienst_einrichten.sh lädt es) – er hört Geräusche als Sätze")
            except Exception as e:
                print("Sprach-Erkennung vor Whisper nicht gestartet:", e)
            try:
                import ereignisse
                if ereignisse.laden(): EREIGNIS = ereignisse; print("Husten, Niesen, Lachen erkennen: an (YAMNet) – werden nicht als Satz beantwortet")
                else: print("!! Husten, Niesen, Lachen erkennen: AUS (yamnet.onnx fehlt)")
            except Exception as e:
                print("Husten/Niesen-Erkennung nicht gestartet:", repr(e)[:100])
        speicher["ausgelagert_2"] = auslagern("nach dem Laden")
        speicher["nach_allem"] = frei(); print(f"Speicher frei, alles geladen: {speicher['nach_allem']} MB")
        if momo.stimme is not None and getattr(momo.stimme, "vi", None) is not None and hasattr(momo.stimme.vi, "fest_laden"):
            # Vietnamesisch immer mit dabei: jetzt laden, nach Gehirn und Whisper, im Hintergrund
            try: momo.stimme.vi.fest_laden()
            except Exception as e: print("  Vietnamesisch: Vorladen nicht gestartet:", repr(e)[:100])
        if momo.stimme:
            speicher["stimme_modus"] = "schnell" if momo.stimme.schnell else "langsam"
            speicher["stimme_schritte"] = momo.stimme.speicher
        messen("start", stimme=bool(momo.stimme), sehen=bool(SEHEN), stimmerkennung=bool(STIMMEN),
               ohren=not getattr(a, "ohne_ohren", False), **speicher)
        if a.text:
            print(f"Du: {a.text}"); momo.antworten(a.text); return
        lauschen(momo, karte, a)
    finally:
        licht_aus(momo, koerper)
        for s in server + [GEHIRN["p"]]:
            if s and s.poll() is None: s.terminate()
        if beenden_["sigterm"]:
            try: sys.stdout.flush(); sys.stderr.flush()
            except Exception: pass
            os._exit(0)


def licht_aus(momo, koerper):
    """Programm endet (Stopp, Neustart, Update, Fehler): Augen zu, Licht aus, Antennen unten, Kopf gerade (
    „display muss ausgehen wenn er aus ist oder neustartet“). Display und Antennen haben eigenen Strom und bleiben sonst, wie sie waren."""
    if momo is not None:
        try: Momo.aus_haltung(momo); return
        except Exception as e: print("  Beenden: Ausschalt-Haltung:", repr(e)[:80], flush=True)
    s_ = getattr(getattr(koerper, "g", None), "s", None)
    if s_ is not None:                                # noch beim Laden: nur das Display
        try: s_.write(b'{"t":"face","expr":"schlafend","fade":300}\n{"t":"idle","on":false}\n{"t":"bright","pct":0}\n')
        except Exception as e: print("  Beenden: Display nicht erreicht:", repr(e)[:80], flush=True)


def ohren_laden(momo, a, gehirn_kleiner):
    """Whisper starten. Passt es nicht: (1) kleineres Gehirn, (2) Stimme entladen, Whisper laden, Stimme danach neu laden,
    (3) ohne Ohren weiterlaufen (Kamera, Konsole, Gesicht).
    Gibt (Prozess oder None, ohne_ohren) zurück."""
    def versuch():
        cache_frei()
        try:
            return hoer.whisper_starten(), True
        except SystemExit as e:
            print(e); return None, False
    p, ok = versuch()
    if not ok and gehirn_kleiner():
        p, ok = versuch()
    if not ok and momo.stimme is not None and not getattr(a, "_umgeladen", False):
        print("Whisper passt nicht neben die Stimme → Stimme entladen, Whisper laden, Stimme danach neu laden")
        E("info", "Speicher knapp: lade Whisper vor der Stimme")
        a._umgeladen = True
        momo.stimme.freigeben(); momo.stimme = None
        p, ok = versuch()
        momo.stimme_laden(a)
    if not ok:
        print("!! Momo läuft OHNE OHREN weiter (Whisper passt nicht in den Speicher): Kamera, Gesicht, Antennen und die "
              "Konsole der Live-Ansicht gehen. Protokoll für die Fehlersuche aufheben.")
        E("info", "Ohren passen nicht in den Speicher – Konsole der Live-Ansicht benutzen")
        messen("ohne_ohren")
    return p, not ok


def sicherungs_faden():
    """Einmal am Tag eine Sicherung des Gelernten (sicherung.py), zum ersten Mal fünf Minuten nach dem Start. Nicht im Gäste-Modus nötig
    zu unterscheiden: gesichert wird, was gespeichert ist."""
    try: import sicherung
    except Exception as e:
        print("  Sicherung: nicht verfügbar –", repr(e)[:80]); return
    time.sleep(300)
    while True:
        try:
            r = sicherung.taeglich()
            if r and r.get("fehler"): print("  Sicherung:", r["fehler"])
        except Exception as e:
            print("  Sicherung:", repr(e)[:100])
        time.sleep(3600)


def lauschen(momo, karte, a):
    print(f"\nMomo hört zu (Weckwort „Momo“{', aus' if a.immer else ''}{', Gäste-Modus' if a.gast else ''}). Strg+C beendet.")
    if not a.still:                                 # alles geladen: Momo sagt, dass er wach ist
        try:                                         # Stimme, Freude-Gesicht und Begrüßen-Geste starten im selben Augenblick
            taub_ = getattr(a, "ohne_ohren", False)
            momo.sprechen(random.choice(S_WACH_TAUB) if taub_ else wach_satz(letzte=momo.gruesse), auftakt="freude",
                          geste="Begrüßen", merken=False, frei=None if taub_ else wach_aufgabe(momo.gruesse))
            momo.gruss_merken()
            momo.ungefragt = 0
        except Exception as e:
            print("  Wach-Meldung:", e)
    else:
        momo.g.zeige("freude", immer=True)
    momo.bereit.set()                               # ab jetzt Begrüßungen (Wach-Meldung war zuerst)
    if hasattr(hoer, "EIGENLAERM"): hoer.EIGENLAERM = momo.eigenlaerm      # unsichere Sätze bei Eigenlärm gefiltert noch einmal hören
    E("zustand", "hört zu")
    threading.Thread(target=momo.von_sich_aus, daemon=True).start()
    threading.Thread(target=momo.leben, daemon=True).start()
    if getattr(a, "ohne_ohren", False):             # Kamera, Berührung, Konsole laufen in eigenen Fäden weiter
        try:
            while True: time.sleep(3600)
        except KeyboardInterrupt:
            return
    letzte, whisper_fehler = 0.0, 0
    try:
        def name_gehoert():                                # sofort, noch während der Mensch spricht: aufmerken
            try:
                w_ = getattr(hoer, "WECK", {})
                selbst_ = UNTERBRECHEN_SELBST and hasattr(momo, "unterbrechen")
                modus_ = ("aus" if not UNTERBRECHEN_AN else momo.unterbrechen["modus"]) if selbst_ else w_.get("beim_sprechen", "aus")
                if momo.spricht.is_set() and w_.get("beim_sprechen", "aus") != "aus" and modus_ != "aus" and not momo.musik_an():
                    if eigener_name_gehoert(momo):         # er sagt gerade selbst „Momo“: kein Zwischenruf, auch nicht in der Messung
                        print(f"  (Unterbrechen: „Momo“ im Ton, Wert {w_.get('p', 0):.2f}, aber Momo sagt gerade selbst seinen Namen: zählt nicht)", flush=True); return
                    # „Momo“ erkannt, während er selbst redet (Soll S-X1). Messung: nur zählen, ob die eigene Stimme auslöst.
                    momo.unterbrechen_n = getattr(momo, "unterbrechen_n", 0) + 1
                    if modus_ == "messen":
                        if selbst_: unterbrechen_takt(momo.unterbrechen, "treffer")
                        print(f"  Unterbrechen (Messung): „Momo“ im Ton erkannt, während Momo spricht (Wert {w_.get('p', 0):.2f}, {momo.unterbrechen_n}. Mal seit dem Start)", flush=True)
                        E("info", f"Unterbrechen (Messung): Treffer Nr. {momo.unterbrechen_n} während Momo spricht"); return
                    if float(w_.get("p", 0) or 0) < UNTERBRECHEN_WERT:
                        print(f"  (Unterbrechen: „Momo“ im Ton nur {w_.get('p', 0):.2f}, unter {UNTERBRECHEN_WERT}: Momo redet weiter)", flush=True); return
                    if momo.stimme is not None and time.monotonic() - getattr(momo, "unterbrochen_t", 0) > 3:
                        momo.unterbrochen_t = time.monotonic()
                        print(f"  Unterbrochen: „Momo“ dazwischengerufen (Wert {w_.get('p', 0):.2f}), Momo hört auf zu reden", flush=True)
                        E("hoert", "„Momo“ dazwischengerufen: Momo hört auf zu reden")
                        momo.stimme.abbrechen(); momo.g.zeige("zuhoeren" if "zuhoeren" in AUSDRUECKE else "neugierig", immer=True)
                        if hasattr(momo, "fortsetzen"): threading.Timer(FORTSETZEN_S, momo.fortsetzen, (getattr(momo.stimme, "abbruch_t", None),)).start()
                        momo.musik_ruf_bis = time.monotonic() + 10.0      # was jetzt kommt, gilt ihm
                        if selbst_: momo.unterbrechen["offen_t"] = time.monotonic()      # folgt ein Satz? sonst war es Fehlalarm
                    return
                if momo.musik_an():
                    # Musik kurz aus: jetzt hört er zu. Der Satz beginnt neu (davor lag nur Musik im Ton), und was in den
                    # nächsten 10 s kommt („stopp“, „mach leiser“), gilt als an ihn gerichtet – auch wenn Whisper den Namen
                    # nicht mehr im Text hat. Ohne das wäre „Momo, stopp“ bei laufender Musik ein langer Satz ohne Namen.
                    # (erste Musik mit Ton am Gerät): die Namens-Erkennung schlug alle 15 s auf die eigene Musik
                    # an (Wert 1,00), die Musik war jedes Mal 8 s weg, und Momo antwortete „Ja?“ ins Radio. Darum jetzt: nur
                    # leiser werden und lauschen. Ob wirklich jemand ruft, entscheidet der Text von Whisper (siehe lauschen).
                    # ein Viertel reichte nicht („stopp“ kam nicht durch). Jetzt fast aus, siehe musik_lausch.
                    jetzt_ = time.monotonic()
                    momo.musik_rufe = [t for t in getattr(momo, "musik_rufe", []) if jetzt_ - t < MUSIK_LAUSCH_FENSTER]
                    f_, s_ = musik_lausch(momo.musik_rufe, jetzt_); momo.musik_rufe.append(jetzt_)
                    momo.musik.leiser_kurz(s_, f_); momo.musik_ton_t = jetzt_
                    print(f"  („Momo“ im Ton bei eigener Musik, Wert {w_.get('p', 0):.2f}: Musik {s_:.0f} s auf {f_ * 100:.0f} %, ein kurzer Befehl wie „stopp“ zählt jetzt)", flush=True)
                    if hasattr(hoer, "WECK"):
                        if f_ < 0.25: hoer.WECK["ruf_bis"] = jetzt_ + s_
                        if momo.musik.ton: hoer.WECK["neu_satz"] = True
                    return
                if not momo.spricht.is_set(): momo.g.zeige("ueberrascht", immer=True)
                E("hoert", "„Momo“ im Ton erkannt")
            except Exception: pass
        if DAZWISCHEN_AN and hasattr(hoer, "DAZW") and momo.stimme is not None:     # Dazwischenreden (dazwischen.py)
            try:
                import dazwischen
                det_ = dazwischen.Dazwischen(); hoer.DAZW["det"] = det_; momo.stimme.bei_ton = det_.gespielt
                hoer.DAZW["cb"] = lambda grund: dazwischen_gehoert(momo, grund)
                print(f"  Dazwischenreden erkennen: an ({'eingeschaltet' if momo.dazw['modus'] == 'an' else 'misst zuerst ' + str(UNTERBRECHEN_PROBE) + ' Antworten still mit'})", flush=True)
            except Exception as e:
                print("  Dazwischenreden erkennen: aus –", repr(e)[:100], flush=True)
        if hasattr(hoer, "WECK"):
            hoer.WECK["cb"] = name_gehoert
            # eigenes Geräusch: Treffer zählen nicht, solange die Antennen fahren. Nicht bei eigener Musik (da tanzen sie durchgehend,
            # und „Momo, stopp“ muss ankommen; dort entscheidet der Text von Whisper).
            hoer.WECK["eigen"] = lambda: momo.ant is not None and not momo.musik_an() and time.monotonic() - getattr(momo.ant, "bewegt_t", -1e9) < WECK_EIGEN_S
        for art, pcm in hoeren(karte, a.schwelle, momo.spricht):
            if time.monotonic() < getattr(momo, "hoertest_bis", 0.0): continue      # Hörtest läuft: der Satz wird dort ausgewertet
            if art in ("start", "kurz") and momo.musik_an() and momo.musik.ton: continue   # das ist die Musik, kein Mensch
            if art == "start":
                HOER["zuletzt"] = HOER["satz_start"] = time.monotonic()
                momo.regt("geräusch", ganz=False)          # im Schlaf: wacht halb auf und lauscht
                E("hoert", "jemand spricht …"); momo.g.zeige("zuhoeren", 200, still=True); continue
            HOER["satz_ende"] = time.monotonic()           # Satz, Ruf oder Kurzes: der Mensch hat aufgehört (mensch_spricht_gerade)
            if art == "kurz":
                print("  (gehört: zu kurz für einen Satz, unter 0,5 s)")
                momo.g.zeige("neugierig", still=True); continue
            if art == "ruf":                               # nur sein Name, kürzer als ein Satz: im Ton erkannt (weckwort.py)
                hoer.WECK["im_satz"] = False
                # Gegenprobe: „Momo“ ist Sprache. Findet die Sprach-Erkennung in dem kurzen Abschnitt keine, war es ein Geräusch
                # die Namens-Erkennung meldete Musik und Klopfen mit Wert 1,00).
                sp_r = VAD.sprache_s(pcm) if VAD and pcm else -1.0
                if 0 <= sp_r < RUF_SPRACHE_S:
                    print(f"  (Name im Ton erkannt, kurz, Wert {hoer.WECK.get('p', 0):.2f}, aber keine Sprache im Abschnitt – {sp_r:.2f} s von {len(pcm) / 32000:.1f} s: Geräusch, zählt nicht)")
                    messen("geraeusch", sprache_s=round(sp_r, 2), dauer_s=round(len(pcm) / 32000, 1), ruf=True); continue
                # Läuft im Hintergrund Sprache (Fernseher), zählt ein kurzer Ton-Treffer nur mit Blick: sonst würde der Film
                # ihn wecken und sogar wieder anschalten, nachdem man „Momo, aus“ gesagt hat.
                if kulisse(momo) and not (SEHEN is not None and SEHEN.schaut_her(min_groesse=NAH_GENUG) and SEHEN.schaut_an(5.0)):
                    print(f"  (Name im Ton erkannt, kurz, Wert {hoer.WECK.get('p', 0):.2f}, aber im Hintergrund läuft Sprache: zählt nicht)"); continue
                if getattr(momo, "schmollt", False):               # schmollt: ein Treffer nur im Ton reicht nicht, Whisper muss den Namen verstehen
                    try: t_r = hoer.erkennen(pcm) if pcm else ""
                    except Exception: t_r = ""
                    if not (t_r and WECKWORT.search(hoer.norm(t_r)) and (hoer.LETZTE.get("logprob") is None or hoer.LETZTE.get("logprob") >= SICHER_LOGPROB)):
                        print("  (Name im Ton erkannt, kurz, aber Momo schmollt und Whisper versteht den Namen nicht klar: zählt nicht)"); continue
                    schmollen_vorbei(momo, True, True)
                if time.monotonic() < momo.ruhe_bis: momo.ruhe_bis = 0.0
                M("Namen „Momo“ im Ton hören", "eigenes Netz auf openWakeWord-Merkmalen", "Jetson")
                print("Du: (Momo gerufen, im Ton erkannt)"); E("hoert", "Momo gerufen")
                momo.regt("ansprache"); HOER["zuletzt"] = letzte = time.monotonic()
                if not momo.spricht.is_set() and not momo.denkt.locked(): momo.hoere("Momo.")
                continue
            t = time.monotonic(); HOER["satz_ende"] = t; t_whisper = t_stimme = 0.0
            telefon_abschluss(momo)                        # ein abgelaufenes Telefonat festhalten (wer, wann, wie lange)
            t_ende = t - hoer.STILLE_ENDE
            satz_beginn = t - (len(pcm) / 32000 if pcm else 0.0)     # Beginn des Satzes (16 kHz, 16 Bit)                  # Sprechende = Beginn der Stille, die den Satz beendet hat
            sid = {}
            ton_ruf = bool(getattr(hoer, "WECK", {}).get("im_satz"))      # „Momo“ im Ton dieses Satzes erkannt
            if VAD:                                        # spricht da wirklich jemand? (Lüfter, Servos, Tippen → nein)
                sp = VAD.sprache_s(pcm)
                if 0 <= sp < VAD.MIN_SPRACHE:
                    if ton_ruf:
                        hoer.WECK["im_satz"] = False
                        print(f"  (Name im Ton erkannt, Wert {hoer.WECK.get('p', 0):.2f}, aber keine Sprache im Abschnitt: zählt nicht)")
                    print(f"  (gehört: Geräusch, keine Sprache – {sp:.1f} s Sprache in {len(pcm) / 32000:.1f} s)")
                    if EREIGNIS:
                        try:
                            kw_ = EREIGNIS.werte(pcm) or {}
                            if kw_.get("klingel", 0.0) >= EREIGNIS.GRENZE: momo.klingel_t = time.monotonic(); print(f"  Klingelton gehört ({kw_['klingel']:.2f})")
                        except Exception: pass
                    E("info", f"Geräusch, keine Sprache ({sp:.1f} s von {len(pcm) / 32000:.1f} s) – überhört")
                    messen("geraeusch", sprache_s=round(sp, 2), dauer_s=round(len(pcm) / 32000, 1))
                    momo.g.zeige("neugierig", still=True); continue
            dt_ = None
            try:
                import geraeusche as _gr
                dt_ = _gr.dauerton(pcm) if pcm and hasattr(_gr, "dauerton") else None
            except Exception as e: print("  Dauerton-Prüfung:", repr(e)[:80])
            if dt_ and dt_["ja"]:                          # Lüfter, Servo: gleichmäßiger Ton ohne Sprache → nicht an Whisper
                momo.dauerton_n = getattr(momo, "dauerton_n", 0) + 1
                if ton_ruf: hoer.WECK["im_satz"] = False
                if momo.dauerton_n <= 5 or momo.dauerton_n % 20 == 0:
                    print(f"  (gehört: gleichmäßiger Dauerton, keine Sprache – {len(pcm) / 32000:.1f} s, Pegel-Streuung {dt_['streuung_db']:.1f} dB, stärkste "
                          f"Frequenz {dt_['hz']} Hz (Anteil {dt_['linie']:.2f}), Lüfter {luefter_stufe()}; {momo.dauerton_n}. Mal seit dem Start, geht nicht an Whisper)", flush=True)
                messen("dauerton", streuung_db=dt_["streuung_db"], hz=dt_["hz"], dauer_s=round(len(pcm) / 32000, 1))
                continue
            if time.monotonic() < momo.medien_bis and hasattr(hoer, "rueckstand_s") and (r_s_ := hoer.rueckstand_s()) > TV_RUECK_S:
                if hasattr(hoer, "weck_nachgezogen"):      # die Namens-Erkennung erst den ganzen Satz prüfen lassen
                    hoer.weck_nachgezogen(0.5); ton_ruf = ton_ruf or bool(getattr(hoer, "WECK", {}).get("im_satz"))
                mensch_tv = SEHEN is not None and (SEHEN.schaut_an(5.0) or SEHEN.schaut_her(min_groesse=VOR_IHM))
                offen_tv = momo.dialog_offen() or kennenlern_offen(momo) or momo.spricht.is_set() \
                    or (getattr(momo, "ruf_folge", 0) > 0 and time.monotonic() - getattr(momo, "ruf_t", -1e9) < RUF_GILT_S)
                if tv_satz_auslassen(True, ton_ruf, r_s_, mensch_tv, offen_tv):
                    momo.tv_aus_n = getattr(momo, "tv_aus_n", 0) + 1
                    if momo.tv_aus_n in (1, 10) or momo.tv_aus_n % 50 == 0:     # nicht jeder Satz: im Fernseh-Modus bis zu 20 je Minute
                        print(f"  (Fernseh-Modus, Hören {r_s_:.1f} s hinterher: Fernsehsatz ohne „Momo“ ausgelassen, {momo.tv_aus_n}. Mal seit dem Start)", flush=True)
                        E("info", f"Fernsehsätze ausgelassen: {momo.tv_aus_n} seit dem Start (Rückstand {r_s_:.1f} s)")
                    if SEHEN is not None and hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft():
                        momo.medien_bis = max(momo.medien_bis, time.monotonic() + MEDIEN_HALTEN)     # der Bildschirm läuft weiter
                    continue
            ereig_w = None
            if EREIGNIS:                                   # Husten, Niesen, Lachen? (CPU, kurz; nur Abschnitte bis 4 s)
                try: ereig_w = EREIGNIS.werte(pcm)
                except Exception as e: print("  Husten/Niesen-Erkennung:", repr(e)[:80])
                if ereig_w and ereig_w.get("klingel", 0.0) >= EREIGNIS.GRENZE:
                    momo.klingel_t = time.monotonic(); print(f"  Klingelton gehört ({ereig_w['klingel']:.2f})")
            if STIMMEN:                                    # Stimme erkennen (CPU) läuft gleichzeitig mit Whisper (GPU)
                th = threading.Thread(target=lambda: sid.update(r=STIMMEN.hoeren(pcm)), daemon=True); th.start()
            try:
                t_w0 = time.monotonic(); text = hoer.erkennen(pcm); t_whisper = time.monotonic() - t_w0
                dk_ = getattr(momo, "dazw_kontext", None)
                if dk_ and text and time.monotonic() - dk_["t"] < DAZW_HINWEIS_S:     # nach dem Dazwischenreden: Momos eigene Worte vorn weg
                    t_neu_ = eigene_worte_weg(text, dk_["gesagt"])
                    if t_neu_ != text: print(f"  (Dazwischenreden: {len(text.split()) - len(t_neu_.split())} Wörter von Momo selbst vorn im Satz gestrichen)", flush=True)
                    text = t_neu_
                M("Hören (Sprache → Text)", "Whisper large-v3-turbo", "Jetson")
                whisper_fehler = 0
            except Exception as e:                       # z. B. HTTP 500 bei vollem Speicher: Satz auslassen, weiterhören
                whisper_fehler += 1
                print(f"  Whisper-Fehler ({whisper_fehler}× hintereinander): {e}"); E("info", f"Whisper-Fehler: {e}")
                messen("whisper_fehler", anzahl=whisper_fehler)
                momo.g.zeige("verwirrt")
                if whisper_fehler >= 5: sys.exit("whisper-server antwortet dauerhaft mit Fehlern – Neustart")
                continue
            t_text = time.monotonic()
            roh_w_ = text or str(hoer.LETZTE.get("text") or "")
            if re.search(r"[^\W\d_]{2}", roh_w_) and not re.search(r"Halluzination|kein Wort|Schleife", str(hoer.LETZTE.get("verworfen") or "")):
                HOER["sprache_t"] = HOER.get("satz_ende", t_text)       # ein Mensch hat gesprochen (auch undeutlich), kein Geräusch
            st_, kw_ = None, None
            if text and (BELEG_AN or _kv["z"] < KANAL_ZAHLEN or _kv["n"] < KANAL_VERGLEICH):      # Mikrofon-Kanäle vergleichen (Zahlen, siehe KANAL_VERGLEICH) und Richtung des Satzes
                try:
                    st_ = stereo_zum_satz(pcm)
                    if st_:
                        kw_ = kanal_werte(st_)
                        if _kv["z"] < KANAL_ZAHLEN:
                            _kv["z"] += 1
                            print(f"  Mikrofon-Kanäle: Kanal 0 {kw_['db0']:.0f} dB, Kanal 1 {kw_['db1']:.0f} dB, Gleichlauf {kw_['gleich']:.2f}, "
                                  f"Versatz {kw_['versatz_ms']:+.2f} ms (Übereinstimmung dort {kw_['passung']:.2f})")
                except Exception as e:
                    st_ = None; print("  Mikrofon-Kanäle:", repr(e)[:80])
            if STIMMEN:
                t_s0 = time.monotonic(); th.join(1.0); t_stimme = time.monotonic() - t_s0
                sn, sa = sid.get("r", (None, 0.0))
                momo.stimme_satz = (sn or None, time.time())      # wem dieser Satz gehört – oder niemandem, wenn die Stimme nicht erkannt ist
                sl3 = getattr(STIMMEN, "LETZTER", {}) or {}        # Stimmen der letzten Sätze, nur im Arbeitsspeicher (für „Wer spricht da?“)
                if text: momo.stimmen_verlauf = (getattr(momo, "stimmen_verlauf", []) + [{"t": time.time(), "name": sn or None, "nah": sn or (sl3.get("name") if time.time() - sl3.get("t", 0) < 8 else None),
                                                                                      "wert": sa if sn else float(sl3.get("wert") or 0.0)}])[-12:]
                if BELEG_AN and text:                             # Lippen und Richtung zu diesem Satz festhalten (wer spricht)
                    try: momo.beleg_satz(sn or None, kw_, t_ende, len(pcm) / 32000); momo.schall_blick()
                    except Exception as e: print("  Wer spricht:", repr(e)[:100])
                if sn:
                    print(f"  Stimme erkannt: {sn} ({sa:.2f})")
                    momo.stimme_person = (sn, sa, time.time()); E("hoert", f"Stimme erkannt: {sn} ({sa:.2f})")
                elif text and getattr(STIMMEN, "LETZTER", {}).get("name") and time.time() - STIMMEN.LETZTER.get("t", 0) < 8:
                    # bisher spurlos: mit dem Wert lässt sich die Grenze am Gerät einstellen
                    sl2 = STIMMEN.LETZTER; zw_ = sl2.get("zweit")
                    print(f"  Stimme nicht erkannt: am ähnlichsten {sl2['name']} ({sl2['wert']:.2f}, Grenze {STIMMEN.GLEICH:.2f})"
                          + (f", danach {zw_[0]} ({zw_[1]:.2f})" if zw_ else "") + (f"; {sl2['sek']:.1f} s Sprache" if sl2.get("sek") else "")
                          + (f", Tonhöhe {sl2['f0']:.0f} Hz" if sl2.get("f0") else "") + (f"; wegen der Tonhöhe ausgeschlossen: {', '.join(sl2['veto'])}" if sl2.get("veto") else "")
                          + (f"; zählt nicht (Abdrücke passen nicht zueinander, neu einlernen): {', '.join(sl2['gesperrt'])}" if sl2.get("gesperrt") else ""))
            # „Machen wir die Musik an.“ wurde als unsicher verworfen (logprob −0,83, Grenze −0,7). Ein klarer
            # Befehl (Musik, still sein, schlafen, Mimik) gilt auch bei etwas unsichererem Hören, bis BEFEHL_LOGPROB.
            gerettet = False
            if not text and str(hoer.LETZTE.get("verworfen", "")).startswith("unsicher"):
                roh_b, lp_b = hoer.RUF.sub("Momo", hoer.LETZTE.get("text") or ""), hoer.LETZTE.get("logprob")
                if roh_b and lp_b is not None and lp_b >= BEFEHL_LOGPROB and klarer_befehl(roh_b, momo.musik_an()) and not stumm_ohne_namen(roh_b):
                    text, gerettet = roh_b, True
                    print(f"  (unsicher gehört, logprob {lp_b:.2f}, aber klarer Befehl: gilt)")
            # Antwort auf „Darf ich mir dein Gesicht merken?“: Ein einzelnes „Ja“ oder „Okay“ hört Whisper oft unsicher oder wirft es als
            # Geräusch weg. Dann nicht schweigen: Momo fragt noch einmal deutlich nach (gespeichert wird nur bei klarem Ja).
            if momo.merken_frage and time.time() - momo.merken_frage[1] < 90 and (not text or hoer.UNSINN.match(text)):
                roh_j = text or hoer.LETZTE.get("text") or ""
                if roh_j and len(roh_j.split()) <= 3 and (JA.search(roh_j) or NEIN.search(roh_j)) and "Schleife" not in str(hoer.LETZTE.get("verworfen")):
                    text, gerettet = roh_j, True
                    hoer.LETZTE["logprob"] = min(hoer.LETZTE.get("logprob") or -9.0, SICHER_LOGPROB - 0.01)     # gilt als undeutlich
                    print(f"  (Antwort auf die Merk-Frage undeutlich gehört: „{roh_j}“ – gilt, Momo fragt nach)")
            if not text and aus_antwort_retten(momo.dialog, hoer.LETZTE.get("text") or "", hoer.LETZTE.get("verworfen"), hoer.LETZTE.get("logprob"), time.monotonic()):
                text, gerettet = hoer.LETZTE.get("text"), True
                hoer.LETZTE["logprob"] = min(hoer.LETZTE.get("logprob") or -9.0, SICHER_LOGPROB - 0.01)     # gilt als undeutlich: Momo fragt nach
                print("  (Antwort auf die Aus-Rückfrage undeutlich gehört – gilt, Momo fragt deutlich nach)")
            ereig_ = EREIGNIS.urteil(ereig_w, text or hoer.LETZTE.get("text") or "") if (EREIGNIS and ereig_w) else None
            if ereig_ and not gerettet:
                momo.ereignis_gehoert(ereig_, ereig_w, bool(text)); letzte = time.monotonic(); continue
            if text and not re.search(r"[^\W\d_]", text) and not gerettet:
                hoer.LETZTE.setdefault("verworfen", "kein Wort darin"); hoer.LETZTE.setdefault("text", text)
                text = ""                                     # „.“ wurde beantwortet
            if not text or (hoer.UNSINN.match(text) and not gerettet):
                if (text or hoer.LETZTE.get("verworfen")) and telefon_an(momo):
                    telefon_setzen(momo, True, verlaengern=True)
                    print(f"  (verworfen während eines Telefonats, Wortlaut nicht im Protokoll – {hoer.LETZTE.get('verworfen', 'Geräusch-Halluzination')})")
                elif text or hoer.LETZTE.get("verworfen"):
                    try: pg_ = f"; Pegel {satz_pegel(pcm):.0f} dB" if pcm else ""          # hängen leise Sätze an Whisper? (log_analyse.py)
                    except Exception: pg_ = ""
                    if dt_: pg_ += f"; Pegel-Streuung {dt_['streuung_db']:.1f} dB, stärkste Frequenz {dt_['hz']} Hz ({dt_['linie']:.2f}), Lüfter {luefter_stufe()}"
                    print(f"  (verworfen: „{hoer.LETZTE.get('text', text)[:80]}“ – {hoer.LETZTE.get('verworfen', 'Geräusch-Halluzination')}{pg_})")
                    E("verworfen", f"{hoer.LETZTE.get('text', text)} – {hoer.LETZTE.get('verworfen', 'Geräusch-Halluzination')}")
                bek_ = bool(STIMMEN) and time.time() - momo.stimme_person[2] < 4 and bool(momo.stimme_person[0])
                blick_ = SEHEN is not None and SEHEN.schaut_her(min_groesse=NAH_GENUG) and SEHEN.schaut_an(5.0)
                if not bek_ and not blick_ and str(hoer.LETZTE.get("verworfen", "")).startswith(("unsicher", "Wiederholungs")) and not menschen_im_raum(momo):
                    momo.fremd_t = (momo.fremd_t + [time.monotonic()])[-12:]
                kulisse_ = (not bek_ and not blick_ and kulisse(momo)) or telefon_an(momo)      # im Telefonat kein „Wie bitte?“, auch bei bekannter Stimme
                if musik_aus_nach_ruf(momo.musik_an(), time.monotonic() - getattr(momo, "musik_ton_t", -1e9), getattr(momo, "musik_rufe", []), time.monotonic()):
                    print("  Musik: „Momo“ in die Musik gerufen, danach nichts Verständliches: Musik aus", flush=True)
                    s_m, _ = momo.musik_tun("aus"); momo.musik_rufe = []
                    momo.sprechen(s_m + " Was wolltest du?", auftakt="neugierig", woertlich=True); letzte = time.monotonic(); continue
                if ton_ruf and not kulisse_ and not telefon_an(momo) and not momo.spricht.is_set() and not momo.denkt.locked() and not momo.musik_an():     # Name im Ton erkannt, Rest unverständlich (nicht bei eigener Musik: da schlägt die Erkennung auf die Musik an)
                    hoer.WECK["im_satz"] = False
                    print("  Momo im Ton erkannt, Satz undeutlich: Momo fragt nach")
                    momo.ruhe_bis = 0.0; momo.regt("ansprache")
                    nachfrage(momo, wahl(S_JA), "neugierig", "Momo"); letzte = time.monotonic(); continue
                roh, lp_r = hoer.RUF.sub("Momo", hoer.LETZTE.get("text") or ""), hoer.LETZTE.get("logprob")
                gw_s = time.monotonic() - getattr(momo, "geweckt_t", -1e9)
                gb_ = geweckt_beleg(gesicht_im_bild(), bek_, bool(ton_ruf) or bool(roh and (WECKWORT.search(hoer.norm(roh)) or VIELLEICHT.search(roh))))
                if geweckt_nachfrage(gw_s, hoer.LETZTE.get("verworfen"), roh, kulisse_, gb_) \
                        and not momo.spricht.is_set() and not momo.denkt.locked() and time.monotonic() > momo.ruhe_bis and not momo.bockig_seit:
                    momo.geweckt_t = -1e9                  # einmal je Aufwachen
                    print("  Aus dem Schlaf geweckt, Satz undeutlich: Momo meldet sich (" + {"name": "sein Name klang an", "stimme": "bekannte Stimme", "gesicht": "Gesicht im Bild"}[gb_] + ")")
                    momo.regt("ansprache"); momo.nachfrage_t = time.monotonic(); momo.geweckt_frage = (time.monotonic(), gb_)
                    nachfrage(momo, wahl(S_GEWECKT), "neugierig", roh); letzte = time.monotonic(); continue
                if gb_ is None and geweckt_nachfrage(gw_s, hoer.LETZTE.get("verworfen"), roh, kulisse_):
                    print("  Aus dem Schlaf geweckt, Satz undeutlich, aber kein Gesicht im Bild, keine bekannte Stimme, kein „Momo“: Momo bleibt still")
                if not text and not hoer.LETZTE.get("verworfen"):
                    print("  (gehört, aber die Spracherkennung lieferte keinen Text: nichts zu tun)")      # sonst bliebe dieser Fall ohne Spur
                if roh and lp_r is not None and lp_r >= RUF_UNKLAR_LP and "Schleife" not in str(hoer.LETZTE.get("verworfen")) \
                        and not momo.spricht.is_set() and not momo.denkt.locked():
                    # sein Name war dabei, der Rest ging im Lärm unter. Bei Kulisse nur, wenn der Name im Text am Satzrand steht.
                    if (WECKWORT.search(hoer.norm(roh)) and (not kulisse_ or name_am_rand(roh))) or (ton_ruf and not kulisse_):
                        print("  Gerufen, aber undeutlich: Momo fragt nach")
                        momo.ruhe_bis = 0.0; momo.regt("ansprache")
                        nachfrage(momo, wahl(S_JA), "neugierig", roh); letzte = time.monotonic(); continue
                    gr_ = time.monotonic() - getattr(momo, "an_mensch_t", -1e9) < FOLGE_FRAGE      # eben jemanden begrüßt: das ist ein Gespräch
                    if not kulisse_ and nachfrage_erlaubt(min(time.monotonic() - momo.letzte, time.monotonic() - getattr(momo, "an_mensch_t", -1e9)), lp_r, len(roh.split()),
                                         getattr(momo, "nachfrage_offen", False), abs(momo.letzte - momo.letzte_mensch) < 1.0 or gr_) \
                            and time.monotonic() > momo.ruhe_bis and not momo.bockig_seit:
                        nz_ = getattr(momo, "nochmal_zeiten", None)
                        if nz_ is None: nz_ = momo.nochmal_zeiten = []
                        st_ = nochmal_stufe(nz_, time.monotonic())
                        if st_ == "still":
                            print("  Im Gespräch undeutlich: eben schon um Wiederholung gebeten, Momo bleibt still")
                            momo.g.zeige("verwirrt", still=True)      # nur das Gesicht, wie beim Zuhören (Servos neben dem Mikrofon)
                            continue
                        nz_.append(time.monotonic()); del nz_[:-4]
                        momo.nachfrage_t = time.monotonic(); momo.nachfrage_offen = True
                        print("  Im Gespräch undeutlich: Momo bittet um Wiederholung" + (" und sagt, was hilft" if st_ == "naeher" else ""))
                        nachfrage(momo, wahl(S_NOCHMAL if st_ == "nochmal" else S_NOCHMAL_NAEHER), "verwirrt", roh); letzte = time.monotonic()
                        if momo.dialog: momo.dialog["t"] = time.monotonic()      # seine eigene Rückfrage (Musikrichtung …) bleibt so lange offen
                        continue
                    if not kulisse_ and VIELLEICHT.search(roh) and time.monotonic() - momo.nachfrage_t > NACHFRAGE_PAUSE and time.monotonic() > momo.ruhe_bis \
                            and momo.zustand != "schlaeft":
                        momo.nachfrage_t = time.monotonic()
                        print("  Klang wie sein Name: Momo fragt, ob er gemeint ist")
                        nachfrage(momo, wahl(S_MEINST), "neugierig", roh); letzte = time.monotonic(); continue
                momo.g.zeige("neugierig", still=True); continue
            woerter = len(re.findall(r"\w+", text))
            momo.sprache = hoer.LETZTE.get("sprache", "de") if hasattr(hoer, "LETZTE") else "de"
            vi = getattr(momo.stimme, "vi", None)
            if momo.sprache == "vi" and vi is not None:
                vi.vorwaermen()                             # vietnamesische Stimme schon laden, während Momo denkt
                if not momo.vi_geprueft and vi.verfuegbar():
                    momo.vi_geprueft = True
                    threading.Thread(target=lambda: print("  Vietnamesisch:", vi.selbsttest(lambda pcm: hoer._anfrage(pcm, "vi", still=True))), daemon=True).start()
            lp = hoer.LETZTE.get("logprob") if hasattr(hoer, "LETZTE") else None
            klar = lp is None or lp >= SICHER_LOGPROB
            try: pegel = satz_pegel(pcm) if pcm else 0.0
            except Exception: pegel = 0.0
            da = SEHEN is not None and SEHEN.schaut_her(min_groesse=NAH_GENUG)
            schaut = da and SEHEN.schaut_an(5.0)       # 5 s: das Hören selbst dauert 1,5–3 s
            sieht = schaut and (time.monotonic() - momo.letzte < IM_GESPRAECH_SIEHT or woerter >= 3 or bool(NAME_KLAR.search(text)))
            angesprochen = klar and not da and (time.monotonic() - momo.letzte < NACHLAUF_BLIND or bool(ANSPRACHE.search(text)))
            # Momo unterhielt sich eine Stunde mit dem Fernseher (74 Antworten). Zwei Ursachen:
            # (1) Die Namens-Erkennung im Ton schlug bei Fernsehsprache falsch an (43 von 44 „Momo gerufen“ kamen nur aus
            #     dem Ton). Der Ton-Treffer zählt darum nur noch bei kurzen Sätzen, bei bekannter Stimme oder mit Blick.
            # (2) Jede Antwort hielt das Gespräch 20 s offen, der Fernseher redete weiter. Ohne Beleg, dass ein Mensch ihn
            #     meint („Momo“, bekannte Stimme, Blick), antwortet er im offenen Gespräch nur noch FOLGE_OHNE_BELEG-mal.
            bekannte_stimme = bool(STIMMEN) and time.time() - momo.stimme_person[2] < 4 and bool(momo.stimme_person[0])
            if (neu_ := aus_deuten(text)) != text:
                print(f"  (als Befehl verstanden: „{text}“ → „{neu_}“)"); text = neu_; woerter = len(re.findall(r"\w+", text))
            im_text = bool(WECKWORT.search(hoer.norm(text)))
            w_ = getattr(hoer, "WECK", {})
            am_anfang = ton_ruf and (w_.get("t", 0) - w_.get("satz_t", -1e9)) < TON_RUF_ANFANG
            kul = kulisse(momo)
            bek_nah = bool(SEHEN is not None and hasattr(SEHEN, "bekannt_nah") and SEHEN.bekannt_nah(30.0))
            tel_ = telefon_an(momo)
            nah_ = pegel >= TON_NAH_DB and w_.get("p", 0) >= TON_NAH_WERT and time.monotonic() >= momo.medien_bis
            war_nah_ = bool(SEHEN is not None and hasattr(SEHEN, "war_nah") and SEHEN.war_nah(TON_TV_NAH_S))
            andere_ = not kul and medien_modus(momo.fremd_t, time.monotonic())        # Menschen reden miteinander (fremde Sätze, kein Bildschirm)
            ton_ok = ton_gilt(ton_ruf, woerter, bekannte_stimme, schaut, am_anfang, kul, bek_nah, tel_, nah=pegel >= TON_NAH_DB, ton_wert=w_.get("p", 0),
                              medien=time.monotonic() < momo.medien_bis or kul, war_nah=war_nah_, andere=andere_)
            musik_laeuft = momo.musik_an()
            ja_nur_ = False
            if ton_ruf and not ton_ok and not im_text and andere_ and not tel_ and not musik_laeuft and w_.get("p", 0) >= TON_NAH_WERT:
                if ruf_unter_menschen(text) == "antworten":
                    ton_ok = True; print(f"  (Name im Ton erkannt, Wert {w_.get('p', 0):.2f}, Menschen reden miteinander, aber der Satz ist eine Frage oder Bitte: zählt)")
                else:
                    ja_nur_ = True; print(f"  (Name im Ton erkannt, Wert {w_.get('p', 0):.2f}, Menschen reden miteinander, keine Frage oder Bitte: Momo sagt nur „Ja?“)")
            if musik_laeuft and ton_ok and not im_text:      # bei eigener Musik zählt der Name nur, wenn Whisper ihn auch im Satz hat
                ton_ok = False; print(f"  (Name im Ton erkannt, Wert {w_.get('p', 0):.2f}, aber Momo spielt Musik und „Momo“ steht nicht im Satz „{text[:40]}“: zählt nicht)")
            elif ton_ruf and not ton_ok and not im_text and not ja_nur_:
                print(f"  (Name im Ton erkannt, Wert {w_.get('p', 0):.2f}, " + ("aber es läuft ein Telefonat: nur „Momo“ im Satz zählt)" if tel_ else
                      "aber Menschen reden gerade miteinander und keiner schaut mich an oder steht nah vor mir: zählt nicht)" if andere_ else
                      "aber im Hintergrund läuft Sprache und weder bekannte Stimme noch Blick noch ein Bekannter nah vor mir: zählt nicht)" if kul
                      else "nicht am Satzanfang, ohne bekannte Stimme und ohne Blick: zählt nicht)"))
            elif ton_ok and not im_text: print(f"  (Name nur im Ton erkannt, Wert {w_.get('p', 0):.2f}: zählt" + (f", Mensch nah ({pegel:.0f} dB)" if nah_ and not (bekannte_stimme or schaut or bek_nah) else "")
                                               + (", Fernsehen läuft, eben stand jemand nah vor mir" if war_nah_ and (kul or time.monotonic() < momo.medien_bis) and not (bekannte_stimme or schaut or bek_nah) else "") + ")")
            if ja_nur_ and time.monotonic() > momo.ruhe_bis and not momo.bockig_seit and momo.zustand != "schlaeft":
                momo.ruf_folge, momo.ruf_nur, momo.ruf_t = 1, True, time.monotonic()       # was jetzt kommt, gilt ihm (ein Satz)
                momo.sprechen(wahl(S_RUF_KURZ), auftakt="neugierig", merken=False); letzte = time.monotonic()
                continue
            erwaehnt_ = im_text and not (vokativ(text) or schaut or woerter <= 4)      # über Momo gesprochen, nicht mit ihm
            if (im_text and not erwaehnt_) or ton_ok: momo.ruf_echt_t = time.monotonic()      # für die Fehlalarm-Prüfung des Unterbrechens
            if erwaehnt_: print("  („Momo“ steht mitten im Satz, ohne Anrede und ohne Blick: über Momo gesprochen, nicht mit ihm)")
            ruf = (im_text and not erwaehnt_) or ton_ok or im_fenster(satz_beginn, getattr(momo, "musik_ruf_bis", 0.0), time.monotonic())   # Name als Anrede, (glaubhaft) im Ton, oder eben bei Musik / dazwischen gerufen (Satzbeginn zählt)
            if musik_laeuft and im_text and not erwaehnt_: momo.musik_ruf_bis = time.monotonic() + 12.0             # wirklich gerufen: was jetzt kommt („mach leiser“), gilt ihm
            if not tel_ and time.monotonic() >= momo.ruhe_bis:
                tz_ = telefon_zeichen(text, SEHEN is not None and hasattr(SEHEN, "handy_gesehen") and SEHEN.handy_gesehen(TELEFON_HANDY_S),
                                      ruf, schaut, woerter, klingel=time.monotonic() - getattr(momo, "klingel_t", -1e9) < KLINGEL_S,
                                      im_gespraech=time.monotonic() - momo.letzte < TELEFON_GESPRAECH_S)
                if tz_:
                    telefon_setzen(momo, True); tel_ = True; momo.telefon_wer = set()
                    print(f"  Telefonat erkannt ({tz_}): Momo hört nur noch auf „Momo“ im Satz, Wortlaut nicht im Protokoll", flush=True)
                    E("zustand", "Telefonat erkannt: hört nur auf „Momo“")
            if ton_ok and not im_text: text = "Momo, " + text[0].lower() + text[1:] if text else "Momo."
            if hasattr(hoer, "WECK"): hoer.WECK["im_satz"] = False
            in_ruhe = time.monotonic() < momo.ruhe_bis
            nf = getattr(momo, "nachfrage_offen", False)      # nach „Wie bitte?“ bleibt das Gespräch nur kurz offen
            beleg = ruf or schaut or bekannte_stimme
            # Abdruck dieses Satzes (None: zu kurz, keine Stimmerkennung, Gäste-Modus). Nur frisch: ein Abdruck vom Satz davor zählt nicht.
            sl_ = getattr(STIMMEN, "LETZTER", None) or {} if STIMMEN and not momo.gast else {}
            v_satz = sl_.get("v") if sl_.get("t", 0) >= time.time() - (time.monotonic() - t) - 0.5 else None
            gleiche_stimme, st_wert = stimme_gleich(getattr(momo, "partner_stimme", []), v_satz, time.monotonic())
            beleg = beleg or gleiche_stimme
            partner_im_bild = gespraech_partner(SEHEN.SICHT.get("person") if SEHEN is not None else None, gesicht_im_bild(6.0), kul,
                                                time.monotonic() - momo.letzte_mensch)
            beleg = beleg or partner_im_bild
            wach = soll_antworten(ANSPRACHE_MODUS, a.immer, ruf, schaut, da,
                                  (satz_seit(satz_beginn, momo.letzte) + FOLGE - NACH_NACHFRAGE) if nf and not partner_im_bild else time.monotonic() - momo.letzte,
                                  getattr(momo, "frage_zuletzt", False) and not nf, in_ruhe,
                                  alt=(schaut and time.monotonic() - letzte < NACHLAUF) or sieht or angesprochen,
                                  auf_mensch=abs(momo.letzte - momo.letzte_mensch) < 1.0 and (beleg or getattr(momo, "folge_n", 0) < FOLGE_OHNE_BELEG),
                                  eigene_frage=getattr(momo, "folge_n", 0) < FOLGE_OHNE_BELEG)
            if wach: momo.folge_n = 0 if beleg else getattr(momo, "folge_n", 0) + 1
            # „Guten Morgen“ weckt ihn auch aus dem Schlafen auf Zuruf („Gute Nacht“ am Abend davor); ausgeschaltet bleibt ausgeschaltet
            if in_ruhe and not ruf and momo.ruhe_bis != float("inf") and klar and woerter <= GRUSS_WOERTER and gruss_zeit(text) == "morgen":
                print("  („Guten Morgen“: beendet das Schlafen auf Zuruf)"); momo.ruhe_bis = 0.0; in_ruhe = False
            if in_ruhe and ruf and not AUS.search(text):     # „Momo“ beendet „Sei still“ und schaltet ihn wieder an
                if momo.ruhe_bis == float("inf"): print("  Wieder an (gerufen)"); E("zustand", "hört zu")
                momo.ruhe_bis = 0.0
            if not wach and not in_ruhe and woerter <= 8 and sprach_bitte(text) and not momo.bockig_seit: wach = True
            if not wach and not in_ruhe and (woerter <= 10 or (momo.dialog or {}).get("art") == "stimme_lernen") and momo.dialog_offen(): wach = True; print("  (Antwort auf Momos Rückfrage: gilt als Ansprache)")      # beim Stimme-Lernen sind lange Sätze erwünscht
            if not wach and not in_ruhe and momo.dolmetsch and klar and not kul: wach = True
            if not wach and not in_ruhe and klar and woerter <= 14 and alltag is not None and alltag.befehl(text) and (da or bekannte_stimme): wach = True
            # Klare Befehle (still sein, schlafen, Mimik) gelten auch ohne „Momo“, damit er sie nicht stumm übergeht
            if not wach and not in_ruhe and klar and woerter <= 7 and (RUHE.search(text) or SCHLAF_BITTE.search(text) or mimik(text)): wach = True
            if not wach and not in_ruhe and ANSPRACHE_MODUS == "name" and du_ansprache(
                    text, klar, woerter, False,
                    schaut or (bool(SEHEN) and SEHEN.schaut_her(min_groesse=VOR_IHM) and SEHEN.SICHT.get("person") not in (None, "?"))):
                wach = True
            if not wach and not in_ruhe and not momo.gast and vorstellung_ansprache(
                    text, klar, woerter, da and bool(SEHEN) and SEHEN.SICHT.get("person") in (None, "?") and not momo.kennt_wohl()):
                wach = True
            # Musik an/aus/lauter/leiser gilt wie die anderen klaren Befehle auch ohne „Momo“ (Tanzen nur, wenn er angesprochen ist)
            if not wach and not in_ruhe and klar and woerter <= 10 and musik is not None \
                    and musik.befehl(text, momo.musik_an()) in ("an", "aus", "lauter", "leiser", "weiter"): wach = True
            if not wach and not in_ruhe and klar and woerter <= 12 and such_auftrag(text): wach = True; print("  (Such-Auftrag am Satzanfang: gilt als Ansprache)")
            # „Erzähl einen Witz“ ist ein Auftrag an ihn, auch ohne „Momo“; „Noch einen!“ kurz nach einem Witz ebenso (nicht, wenn ein Fernseher läuft)
            if not wach and not in_ruhe and woerter <= 10 and not kul and not momo.bockig_seit and (momo.sprache or "de") == "de" \
                    and witz_bitte(text, time.monotonic() - getattr(momo, "witz_t", -1e9) < WITZ_NOCH_S):
                wach = True; print("  (Bitte um einen Witz: gilt als Ansprache)")
            # Ausschalten gilt immer, wenn sein Name dabei ist oder der kurze Satz klar verstanden wurde, auch mitten im Gespräch
            if not wach and AUS.search(text) and woerter <= 8 and (ruf or (klar and woerter <= 5 and not medien_modus(momo.fremd_t, time.monotonic()))): wach = True
            if gerettet and not in_ruhe: wach = True
            if not wach and not in_ruhe and klar and gruss(text) and not momo.bockig_seit and (da or schaut or ruf) and not tel_ \
                    and not gruss_an_andere(text, (SEHEN.namen() if SEHEN is not None and hasattr(SEHEN, "namen") else []) + ([BESITZER] if BESITZER else [])):
                wach = True; print("  (Gruß oder Abschied: gilt als Ansprache)")
            if not wach and not in_ruhe and ANSPRACHE_MODUS == "name" and klar and da and schaut and woerter >= 3 and DU.search(text) and not kul and not momo.bockig_seit:
                wach = True; print("  (jemand steht vor Momo, schaut ihn an und spricht ihn mit „du“ an: gilt als Ansprache)")
            # Folgesatz nach dem Ruf: wer „Momo“ gesagt hat, wird weiter gehört, auch wenn die Kamera ihn nicht sieht
            # Bei eigener Musik gilt ein kurzer, klar verstandener Musik-Befehl auch ohne Namen („Stopp“, „Musik aus“, „leiser“, „weiter“)
            if not wach and not in_ruhe and musik_laeuft and klar and woerter <= 4 and musik is not None \
                    and musik.befehl(text, True) in ("aus", "lauter", "leiser", "weiter", "zurueck", "nochmal"):
                wach = True; momo.musik_rufe = []; print("  (kurzer Musik-Befehl bei laufender Musik: gilt als Ansprache)")
            folge_ruf = False
            if not wach and not in_ruhe and not momo.bockig_seit and folge_nach_ruf(getattr(momo, "ruf_folge", 0), getattr(momo, "ruf_nur", False), time.monotonic() - momo.letzte, klar, text,
                                                                                           time.monotonic() - getattr(momo, "ruf_t", -1e9)):
                wach = folge_ruf = True; print(f"  (Folgesatz nach „Momo“: gilt als Ansprache, noch {momo.ruf_folge - 1} weitere ohne Namen)")
            zeigt_ = False
            if not in_ruhe and not momo.bockig_seit and (momo.sprache or "de") == "de" and SEHEN is not None and hasattr(SEHEN, "war_nah"):
                zeigt_ = zeig_ansprache(text, klar, woerter, SEHEN.war_nah(ZEIG_MENSCH_S), medien_modus(momo.fremd_t, time.monotonic()) or time.monotonic() < momo.medien_bis
                                        or (hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft()), time.monotonic() - momo.zeig_t < ZEIG_FOLGE_S)
                if zeigt_ and not wach: print("  (jemand zeigt Momo etwas: gilt als Ansprache, auch wenn das Gezeigte das Gesicht verdeckt)")
                wach = wach or zeigt_
            # Telefonat: „Momo, ich telefoniere“ schaltet den Telefon-Modus an; „Momo, ich bin fertig“ aus
            lern_wer_ = (SEHEN.SICHT.get("person") if SEHEN is not None and SEHEN.SICHT.get("person") not in (None, "?") else None)
            if wach and not in_ruhe and im_text and TELEFON_SATZ.search(text) and not TELEFON_ENDE.search(text):
                telefon_setzen(momo, True); momo.ruf_folge = 0; momo.nachfrage_offen = False
                if bekannte_stimme or lern_wer_: momo.telefon_wer = {momo.stimme_person[0] if bekannte_stimme else lern_wer_}
                print("  Telefon-Modus an (gesagt): Momo hört nur noch auf „Momo“ im Satz, Wortlaut nicht im Protokoll", flush=True); E("zustand", "Telefonat: hört nur auf „Momo“")
                momo.sprechen("Okay, ich bin leise, bis du fertig telefoniert hast.", auftakt="neugierig", mensch=text, merken=False, woertlich=True)
                letzte = time.monotonic(); continue
            if tel_ and im_text and TELEFON_ENDE.search(text):
                telefon_setzen(momo, False); tel_ = False
                print("  Telefon-Modus aus (gesagt)", flush=True); E("zustand", "hört zu")
                telefon_abschluss(momo)
            jetzt_ = time.monotonic()
            if tel_:
                if bekannte_stimme: momo.telefon_wer = getattr(momo, "telefon_wer", set()) | {momo.stimme_person[0]}
                telefon_setzen(momo, True, jetzt_, verlaengern=True)      # jeder gehörte Satz verlängert
                kurz_t = ruf_satz(text) if im_text else text
                if wach and not in_ruhe and not telefon_gemeint(im_text, kurz_t, text):
                    wach = False
                elif wach and not in_ruhe:
                    print("  Im Telefon-Modus gerufen: Momo antwortet und hört danach weiter nur auf seinen Namen")
                    if kurz_t != text and telefon_gemeint(True, kurz_t, kurz_t): text = kurz_t; woerter = len(re.findall(r"\w+", text))
                    momo.ruf_folge = 0
            # Fernseher/Video läuft: nur noch antworten, wenn klar er gemeint ist (Name am Satzrand, bekannte Stimme oder Blick)
            medien_vor = jetzt_ < momo.medien_bis
            film_ = SEHEN is not None and hasattr(SEHEN, "schirm_laeuft") and SEHEN.schirm_laeuft()
            if not film_ and getattr(momo, "selbst_bild", None) and momo.selbst_bild["art"] != "foto":     # Video von Momo ohne Menschengesicht
                film_ = selbstbild.laeuft(momo.selbst_bild, time.time(), bool(SEHEN is not None and hasattr(SEHEN, "schirme") and SEHEN.schirme()))
            if not film_ and medien_modus(momo.fremd_t, jetzt_) and not schirm_lief() and not medien_vor and jetzt_ - getattr(momo, "medien_ohne_t", -1e9) > MEDIEN_HALTEN:
                momo.medien_ohne_t = jetzt_
                print("  (mehrere fremde Sätze, aber kein laufender Bildschirm gesehen: kein Fernseh-Modus)")
            if medien_belegt(momo.fremd_t, jetzt_, schirm_lief()) or film_:
                momo.medien_bis = max(momo.medien_bis, (jetzt_ if film_ else momo.fremd_t[-1]) + MEDIEN_HALTEN)
                if not medien_vor: print("  Fernseher/Video erkannt: Momo hört nur mit, bis es still ist oder er gerufen wird"); E("zustand", "hört mit (Fernseher oder Video läuft)")
            medien = jetzt_ < momo.medien_bis
            if medien and wach and not in_ruhe and not tel_:
                vor_ihm = SEHEN is not None and SEHEN.schaut_her(min_groesse=VOR_IHM) and SEHEN.schaut_an(5.0)
                kurz_ = ruf_satz(text) if im_text else text      # der Satz mit seinem Namen, ohne die Fernseh-Sprache davor und dahinter
                mensch_ = bekannte_stimme or schaut or bek_nah or gesicht_im_bild(120.0)      # ein Mensch im Raum, nicht nur der Bildschirm
                gemeint = (im_text and not erwaehnt_ and ((name_am_rand(kurz_) and mensch_) or bekannte_stimme or schaut)) or (ton_ok and (bekannte_stimme or schaut or bek_nah)) \
                    or (bekannte_stimme and schaut and klar) or (vor_ihm and klar) or bool(AUS.search(text) and ruf) \
                    or (schaut and (kennenlern_offen(momo) or (klar and bool(vorstellung(text))))) \
                    or folge_ruf or zeigt_                   # ein Mensch im Raum stellt sich vor, antwortet auf Momos Frage, redet nach dem Ruf weiter oder zeigt ihm etwas
                if gemeint:
                    print("  Im Fernseh-Modus gerufen: Momo antwortet und hört danach weiter nur mit")
                    if kurz_ != text and name_am_rand(kurz_):
                        print(f"  (Fernseher läuft: nur der Satz mit „Momo“ zählt: „{kurz_[:80]}“; der Rest fällt weg)")
                        text = kurz_; woerter = len(re.findall(r"\w+", text))
                else: wach = False
            # Kurz nach dem Aufwach-Satz: ohne Beleg ist der Satz Kulisse, kein Gespräch (siehe GEWECKT_OFFEN). „Sei still“, Schlafen und
            # Ausschalten gelten immer.
            gf_t, gf_w = getattr(momo, "geweckt_frage", (-1e9, None))
            unbelegt_ = bool(wach and not in_ruhe and not gerettet and not (AUS.search(text) or RUHE.search(text) or SCHLAF_BITTE.search(text))
                             and not nach_wecken_gilt(time.monotonic() - gf_t, gf_w, beleg or zeigt_ or da or gesicht_im_bild(10.0)))
            if unbelegt_: wach = False
            elif wach: momo.geweckt_frage = (-1e9, None)     # ein Satz hat gegolten: ab hier ist es ein gewöhnliches Gespräch
            schmollt_ = getattr(momo, "schmollt", False)
            if schmollt_ and not schmollen_vorbei(momo, im_text, klar): wach = False      # schmollt: nur „Momo“ im klar verstandenen Satz zählt
            elif schmollt_: wach = True
            if not wach and not in_ruhe and aus_rueckfrage_antwort(momo.dialog, text, time.monotonic()):
                wach = True; print("  (kurzes Ja oder Nein auf die Aus-Rückfrage: gilt als Ansprache, auch bei Fernseher oder Telefonat)")
            if wach and ruf and not folge_ruf: momo.ruf_folge, momo.ruf_nur, momo.ruf_t = RUF_FOLGEN, bool(NUR_RUF.fullmatch(text)), time.monotonic()      # gerufen: die nächsten Sätze gelten ihm
            elif wach and folge_ruf: momo.ruf_folge, momo.ruf_nur, momo.ruf_t = (0 if medien or tel_ else momo.ruf_folge - 1), False, time.monotonic()
            # Wessen Stimme ist das Gespräch? Fest steht es, wenn der Satz sicher an Momo ging („Momo“ im Text, Blick, Gruß oder Bitte um
            # eine Sprache ohne Fernseher im Hintergrund); danach schreibt jeder passende Satz die Stimme fort.
            if wach and v_satz is not None:
                anker_ = im_text or schaut or zeigt_ or (klar and not kul and not medien and bool(gruss(text) or sprach_bitte(text)))
                if anker_ or gleiche_stimme: momo.partner_stimme = partner_merken(getattr(momo, "partner_stimme", []), v_satz, time.monotonic(), gleiche_stimme)
                if gleiche_stimme and not (ruf or schaut or bekannte_stimme): print(f"  (dieselbe Stimme wie eben, Ähnlichkeit {st_wert:.2f}, Grenze {PARTNER_GLEICH:.2f}: Gespräch bleibt offen, auch ohne Kamera)")
            elif not wach and v_satz is not None and getattr(momo, "partner_stimme", None) and not in_ruhe:
                print(f"  (andere Stimme als eben: Ähnlichkeit {st_wert:.2f}, Grenze {PARTNER_GLEICH:.2f})")
            if wach and momo.musik_an(): momo.musik.pause(8.0); momo.musik_gespraech_t = time.monotonic()   # während er denkt und antwortet, bleibt die Musik aus; danach Gespräch (musik_halten)
            # unter −100 dB ist es kein Mikrofon-Ton (Konsole, Prüflauf mit leerem Ton): dort gilt die Grenze nicht
            leise_ = bool(wach and pcm and not ruf and -100.0 < pegel < LEISE_DB and not momo.dialog_offen() and not getattr(momo, "frage_zuletzt", False)
                          and not getattr(momo, "merken_frage", None))
            if leise_: wach = False                          # sehr leise und ohne „Momo“: ein Gespräch weiter weg, nicht für ihn
            vage_ = bool(wach and pcm and pegel > -100.0 and not ruf and not im_text and vage_ohne_namen(lp, getattr(momo, "frage_zuletzt", False), bool(SEHEN is not None and SEHEN.SICHT.get("anzahl", 0) > 1),
                                                                                         partner=(bekannte_stimme or gleiche_stimme or partner_im_bild) and not kul and time.monotonic() - momo.letzte < PARTNER_VAGE_S)
                         and not momo.dialog_offen() and not getattr(momo, "merken_frage", None))
            if vage_:
                wach = False; print(f"  (ohne „Momo“ und nicht klar verstanden, Sicherheit {lp:.2f}: nicht beantwortet)")
            if wach and pcm and pegel > -100.0:              # wie laut der Mensch spricht: danach richtet sich die Lautstärke der Antwort
                nah_ = False
                try: nah_ = bool(SEHEN is not None and SEHEN.schaut_her(min_groesse=VOR_IHM))
                except Exception: pass
                momo.pegel_mensch = (pegel, nah_, time.monotonic())
                pm_ = getattr(momo, "pegel_mittel", None)
                momo.pegel_mittel = pegel if pm_ is None else 0.85 * pm_ + 0.15 * pegel
            grund = "niemand vor der Kamera" if not da else "du schaust mich nicht an" if not schaut else "jemand da, aber kein Gespräch"
            if time.monotonic() < momo.ruhe_bis: grund = "ich bin ausgeschaltet" if momo.ruhe_bis == float("inf") else "ich soll still sein"
            elif tel_: grund = "es läuft ein Telefonat"
            elif medien: grund = "Fernseher oder Video läuft, ich höre nur mit"
            if getattr(momo, "schmollt", False): grund = "ich schmolle, bis mich jemand klar mit „Momo“ anspricht"
            if leise_: grund = f"sehr leise ({pegel:.0f} dB, Grenze {LEISE_DB:.0f}), wohl weiter weg"
            if unbelegt_: grund = "eben erst aufgewacht, und weder ein Gesicht noch eine bekannte Stimme"
            t_ges_ = time.monotonic() - t; t_w_, t_s_ = t_whisper, t_stimme
            print(f"Du ({t_ges_:.1f} s hören = Whisper {t_w_:.1f} + Stimme {t_s_:.1f} + Rest {max(0.0, t_ges_ - t_w_ - t_s_):.1f}{f', {pegel:.0f} dB' if pcm else ''}{f', Sicherheit {lp:.2f}' if lp is not None else ''}{', Vietnamesisch' if momo.sprache == 'vi' else ''}"
                  f"{', Vergleich ' + hoer.LETZTE['vergleich'] if hasattr(hoer, 'LETZTE') and hoer.LETZTE.get('vergleich') else ''}): "
                  + (f"[Telefonat, Wortlaut nicht im Protokoll, {woerter} Wörter]" if tel_ and not wach else text)
                  + ("" if wach else f"   (kein „Momo“, {grund}, keine klare Ansprache: ignoriert)")
                  + ("   [Momo gerufen]" if wach and ruf else "   [Gespräch läuft]" if wach else ""))
            E("sagt", text) if wach else E("info", "gehört während eines Telefonats (Wortlaut nicht gezeigt)" if tel_ else f"gehört, aber ohne „Momo“: {text}")
            if wach:                                         # Ablauf dieser Äußerung für die Seite Gespräche (Soll S-N1)
                try:
                    lp_a = hoer.LETZTE.get("logprob") if hasattr(hoer, "LETZTE") else None
                    E("ablauf", f"gehört in {time.monotonic() - t:.1f} s, Sprache {SPRACH_NAME.get(momo.sprache, momo.sprache)}" + (f", Sicherheit {lp_a:.2f} (0 = sicher)" if isinstance(lp_a, (int, float)) else ""))
                    E("ablauf", "gilt ihm: " + ("„Momo“ im Satz" if im_text else "„Momo“ im Ton erkannt" if ton_ok else "Antwort auf Momos Rückfrage" if momo.dialog_offen() else "Gespräch läuft")
                      + (", du schaust ihn an" if schaut else "") + (f", Stimme von {momo.stimme_person[0]} ({momo.stimme_person[1]:.2f})" if bekannte_stimme else "")
                      + (f", dieselbe Stimme wie eben ({st_wert:.2f})" if gleiche_stimme else ""))
                except Exception: pass
            if not wach and not in_ruhe and not kul and VIELLEICHT.search(text) and woerter <= 6 and time.monotonic() - momo.nachfrage_t > NACHFRAGE_PAUSE \
                    and momo.zustand != "schlaeft":
                momo.nachfrage_t = time.monotonic()
                print(f"Du: {text}   (klang wie sein Name: Momo fragt, ob er gemeint ist)")
                nachfrage(momo, wahl(S_MEINST), "neugierig", text); letzte = time.monotonic(); continue
            if not wach:
                if st_ and kw_ and _kv["n"] < KANAL_VERGLEICH and klar and woerter >= 3 and not momo.spricht.is_set() and not momo.denkt.locked() \
                        and hasattr(hoer, "_anfrage"):
                    _kv["n"] += 1
                    threading.Thread(target=kanal_vergleich, args=(st_, kw_, text, lp, momo.sprache or "de"), daemon=True).start()
                elif _hv["n"] < HOER_VERGLEICH and klar and woerter >= 3 and pcm and not momo.spricht.is_set() and not momo.denkt.locked() \
                        and hasattr(hoer, "_anfrage") and hasattr(hoer, "RATE"):
                    _hv["n"] += 1
                    threading.Thread(target=hoer_vergleich, args=(pcm, text, time.monotonic() - t, momo.sprache or "de"), daemon=True).start()
                elif RAUSCHFILTER_MESSEN and _rv["n"] < RAUSCHFILTER_VERGLEICH and klar and woerter >= 3 and pcm and not momo.spricht.is_set() and not momo.denkt.locked() \
                        and hasattr(hoer, "entrauschen"):
                    _rv["n"] += 1
                    threading.Thread(target=rauschfilter_vergleich, args=(pcm, text, lp, momo.sprache or "de"), daemon=True).start()
                # Zuhören und lernen: klar Verstandenes hebt er auf und wertet es in der nächsten Pause aus. Nur wenn ein
                # Bekannter da ist (Einwilligung beim Kennenlernen) und nie im Gäste-Modus; bleibt auf dem Roboter.
                # Wer spricht? Nur die erkannte Stimme eines Bekannten zählt (Stimmerkennung, gerade eben). Fernseher, Video und
                # Telefon-Lautsprecher haben fremde Stimmen: daraus lernt er nichts (
                # Zeit drüber nach, auch wenn er fernsehen schaut, statt sich auf das Wesentliche zu konzentrieren“).
                wer = momo.stimme_person[0] if STIMMEN and time.time() - momo.stimme_person[2] < 4 else None
                if not wer and not schaut and woerter >= 2 and not ruf and not menschen_im_raum(momo):   # fremde Stimme, nicht an ihn: zählt für „Fernseher läuft“
                    momo.fremd_t = (momo.fremd_t + [time.monotonic()])[-12:]             # (nicht, wenn Menschen im Raum sind, die miteinander reden)
                wer_lernt = mithoer_wer(momo) if wer else None      # zum Lernen nur deutlich erkannt
                if MITHOEREN and klar and lp is not None and woerter >= 4 and wer_lernt and not momo.gast and momo.sprache == "de" and not tel_ \
                        and time.monotonic() > momo.ruhe_bis:
                    momo.mitgehoert = (momo.mitgehoert + [(time.monotonic(), wer_lernt, text)])[-MIT_MAX:]
                    momo.gehoert_t = time.monotonic()
                elif TV_MERKEN and not wer and lp is not None and lp >= TV_LOGPROB and woerter >= 5 and not momo.gast \
                        and not momo.tiefschlaf:
                    momo.tv = (momo.tv + [(time.time(), text)])[-TV_MAX:]      # fremde Stimme: Fernseher, Video, Radio
                # Ruhig zuhören. Eine Gefühlsregung nur, wenn ein Bekannter spricht und das Wort klar ist (lachen bei „haha“,
                # traurig bei „leider“), höchstens alle 10 s. Bei fremden Stimmen (Fernseher) bleibt das Gesicht ruhig.
                aus = gefuehl(text) if wer and klar else "zuhoeren"
                if aus in ("spricht", "freude", "neugierig") or time.monotonic() - getattr(momo, "regung_t", 0) < 10: aus = "zuhoeren"
                else: momo.regung_t = time.monotonic()
                momo.g.zeige(aus); continue
            # Zögern ist noch keine Antwort: im offenen Gespräch (ohne „Momo“) wartet er auf den Rest und hängt das Zögern davor
            if not ruf and zoegern(text) and not momo.dialog_offen():
                momo.zoegern = (text, time.monotonic())
                print("  (zögert, Momo wartet auf die eigentliche Antwort)", flush=True); E("zustand", "wartet")
                momo.g.zeige("neugierig" if "neugierig" in AUSDRUECKE else "zuhoeren"); continue
            z_ = getattr(momo, "zoegern", None)
            if z_ and time.monotonic() - z_[1] < ZOEGERN_WARTEN and not ruf: text = z_[0].rstrip() + " " + text
            momo.zoegern = None
            momo.regt("ansprache")
            messen("hoeren", whisper_s=round(t_text - t, 2), satz_s=round(len(pcm) / 32000, 1))
            # Stimme nachlernen: nur wenn genau ein Mensch vor der Kamera steht, Momo ihn kennt, er Momo ansieht, der Satz klar
            # verstanden und an Momo gerichtet war und kein Fernseher läuft (stimmerkennung.nachlernen)
            if STIMMEN and hasattr(STIMMEN, "nachlernen") and klar and schaut and not momo.gast and not medien and SEHEN \
                    and SEHEN.SICHT.get("anzahl", 0) == 1 and SEHEN.SICHT.get("person") not in (None, "?") and len(text.split()) >= 3 \
                    and not (hasattr(SEHEN, "mehrere_menschen") and SEHEN.mehrere_menschen()):      # Marc saß im Dunkeln daneben
                try:
                    r_ = STIMMEN.nachlernen(SEHEN.SICHT["person"])
                    if r_: print("  " + r_)
                    if r_.startswith("Stimme von"): E("merken", r_)
                except Exception as e_: print("  Stimme nachlernen:", repr(e_)[:100])
            momo.letzter_lp = lp                          # für LERN_LOGPROB in antworten()
            try:
                momo.hoere(text, t_ende=t_ende, sicher=klar, fueller=True)
            except Exception as e_:                       # ein Fehler in einer Antwort beendet nicht mehr das ganze Programm
                import traceback
                print("  FEHLER in der Antwort (Momo hört weiter):", repr(e_)[:200], flush=True); traceback.print_exc()
                E("fehler", f"Antwort: {repr(e_)[:100]}")
                try: momo.sprechen("Da ist bei mir gerade etwas schiefgegangen. Sag es bitte noch einmal.", auftakt="verlegen", woertlich=True)
                except Exception: pass
            letzte = time.monotonic()
    except KeyboardInterrupt:
        momo.g.zeige("muede", 400, immer=True); print("\nTschüss.")


if __name__ == "__main__":
    main()
