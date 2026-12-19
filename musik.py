#!/usr/bin/env python3
"""musik.py – Momo spielt Musik und findet den Takt, damit er dazu tanzen kann.

Quellen:
  titel   ein Lied nach Name: Suche bei SoundCloud über yt-dlp (MOMO_MUSIK_QUELLE=soundcloud, Standard; „youtube“ oder „aus“).
          Hinweis: Das Abgreifen des Tons ohne die offizielle Seite ist von den Nutzungsbedingungen der Anbieter nicht gedeckt.
          Für Vorführungen MOMO_MUSIK_QUELLE=aus setzen, dann bleiben Radio und eigene Dateien.
  radio   Internetradio über das offene Verzeichnis radio-browser.info (Sendername oder Richtung: Jazz, Rock, Pop …)
  lokal   eigene Dateien in /opt/momo/musik (mp3, flac, ogg, m4a, wav, opus)
An das Internet geht nur der Suchbegriff (Liedtitel, Sender).

Wiedergabe: ffmpeg wandelt alles in 24 kHz mono (float32), ein aplay-Strom auf dem ReSpeaker Lite. Das Gerät lässt sich nur
einmal öffnen: will Momo sprechen (Stimme.bitte) oder hat jemand „Momo“ gerufen (pause()), gibt die Musik das Gerät frei und
macht danach weiter.

Takt: Energie unter 200 Hz je 21 ms → Anstiege („Schläge“) → Autokorrelation über 8 s → Schlagabstand (80–180 je Minute) und
Lage des nächsten Schlags. beat(i, periode) wird im Takt aufgerufen (gespraech.py bewegt Antennen und Gesicht dazu).

Test ohne Roboter:  python3 musik.py datei.mp3      (spielt nichts ab, zeigt den gefundenen Takt)
"""
import difflib, glob, json, os, re, subprocess, sys, threading, time, urllib.parse, urllib.request
import numpy as np
try: import echo                                 # Echo-Unterdrückung: bekommt jeden Block, der an den Lautsprecher geht
except Exception: echo = None

RATE = 24000
BLOCK = RATE // 10                              # 100 ms je Schreibvorgang
GERAET = "plughw:CARD=Lite,DEV=0"
ORDNER = os.environ.get("MOMO_MUSIK_ORDNER", "/opt/momo/musik")
# Reihenfolge der Quellen für Lieder nach Titel, durch Komma getrennt: soundcloud, youtube; „aus“ schaltet beide ab.
# erst SoundCloud, findet sich dort nichts, YouTube.
QUELLE = os.environ.get("MOMO_MUSIK_QUELLE", "soundcloud,youtube")
PEGEL = float(os.environ.get("MOMO_MUSIK_PEGEL", "0.5"))            # 0…1, Lautstärke gegenüber Momos Stimme (MESSEN am Gerät)
ZIEL_RMS = 0.10                                 # darauf wird die Musik eingepegelt, dann × pegel
PUFFER_S = 180                                  # s Ton, die in einer Pause (Momo spricht oder hört zu) vorgehalten werden, damit das Laden nicht stockt
WARTEN_S, WARTEN_TITEL_S = 15, 40               # s bis zum ersten Ton: Radio / Lied über yt-dlp (lädt erst die Seite). MESSEN
ALSA_VERZUG = 0.39
                                                # 420 ms nach dem Schreiben im Mikrofon, davon rund 30 ms Weg Mikrofon; bis dahin 0,2 s angenommen)
TAKT_ANSTIEG_S = 0.0                            # s: so viel später als der Schlag meldet die Energie-Kurve den Anstieg (Simulation: im Mittel 0; MESSEN)
TANZ_VORLAUF_S = 0.03                           # s: Weg des Befehls bis zum Servo (Annahme; MESSEN)
RADIO_API = ["https://de1.api.radio-browser.info", "https://all.api.radio-browser.info"]
# Rückfall, wenn das Senderverzeichnis nicht antwortet (Adressen MESSEN am Gerät)
RADIO_FEST = [("Deutschlandfunk Nova", "https://st03.sslstream.dlf.de/dlf/03/128/mp3/stream.mp3"),
              ("SomaFM Groove Salad", "https://ice1.somafm.com/groovesalad-128-mp3")]
RICHTUNG = {"jazz": "jazz", "rock": "rock", "pop": "pop", "klassik": "classical", "klassische": "classical", "classical": "classical",
            "chill": "chillout", "lofi": "lofi", "lo-fi": "lofi", "techno": "techno", "house": "house", "hip hop": "hiphop",
            "hiphop": "hiphop", "hip-hop": "hiphop", "rap": "rap", "schlager": "schlager", "80er": "80s", "achtziger": "80s",
            "90er": "90s", "neunziger": "90s", "oldies": "oldies", "metal": "metal", "reggae": "reggae", "elektro": "electronic",
            "electro": "electronic", "dance": "dance", "disco": "disco", "soul": "soul", "blues": "blues", "country": "country",
            "kinderlieder": "children", "weihnacht": "christmas", "weihnachtsmusik": "christmas", "nachrichten": "news"}

# ------------------------------------------------------------------ Befehle erkennen
_MWORT = r"musik|music|radio|lied\w*|song\w*|sender|nhạc|soundcloud|youtube|track|playlist"
_VERB = r"spiel\w*|mach\w*|schalt\w*|start\w*|leg\w*|play|put on|turn on|bật|mở"
_RICHT = "|".join(re.escape(k) for k in ("jazz", "rock", "pop", "klassik", "chill", "lofi", "techno", "house", "hip hop", "hiphop", "rap",
                                              "schlager", "oldies", "metal", "reggae", "elektro", "disco", "soul", "blues", "country"))
AN = re.compile(rf"\bsuch\w*\b.{{0,30}}\b(so\w{{1,3}}[ -]?cloud|you[ -]?tube)\b|\bsuch\w*\b.{{0,20}}\bnach\s+(musik|music|(einem |ein paar )?(lied\w*|songs?))\b|\b({_VERB})\b.{{0,30}}\bso\w{{1,3}}[ -]?cloud\b|\b({_VERB})\b.*\b({_MWORT})\b|\b({_MWORT})\b\s+(an|on|spielen|abspielen|anmachen|hören)\b|\bspielmusik\b|^\W*(?:momo\W+)?spiel(?:e|st)?\s+(?!mit\b|nicht\b|doch\b|kein|mal mit\b|bitte mit\b|du\b|ich\b|wir\b)[A-ZÄÖÜ0-9]\S+|\b(spiel\w*|play)\b.+\b(von|by)\b\s+\w+"
                rf"|\b(spiel\w*|play)\b.{{0,20}}\b({_RICHT})\b|\bmach\w*\b.{{0,12}}\b({_RICHT})\b.{{0,6}}\ban\b", re.I)
AUS = re.compile(rf"\b({_MWORT})\b.{{0,12}}\b(aus|stopp?\w*|weg|off|tắt)\b|\b(mach\w*|schalt\w*|turn)\b.{{0,20}}\b({_MWORT})\b.{{0,10}}\b(aus|off)\b"
                 rf"|\bstopp?\b.{{0,8}}\b({_MWORT})\b|\btắt nhạc\b", re.I)
AUS_KURZ = re.compile(r"^\W*(momo\W+)?(stopp?|aus|ausmachen|mach aus|hör auf|genug|ruhe|sei still|stop it|that's enough|dừng lại|thôi|para|para ya|basta|ya basta|detente|ap[aá]ga(lo|la|te)?|silencio)\W*$", re.I)
LAUTER = re.compile(r"\blauter\b|\blouder\b|\bto hơn\b|\bmehr lautstärke\b|\bm[aá]s (alto|fuerte)\b|\bsube el volumen\b", re.I)
LEISER = re.compile(r"\bleiser\b|\bquieter\b|\bnhỏ hơn\b|\bnicht so laut\b|\bzu laut\b|\bm[aá]s bajo\b|\bbaja el volumen\b|\bmuy alto\b", re.I)
WEITER = re.compile(r"\bnächste[rs]?\b.{0,10}\b(lied|song|sender|track)?|\b(anderes|anderen|was anderes)\b.{0,10}\b(lied|song|sender)?|\bskip\b|\bnext\b", re.I)
# „Hör auf zu tanzen“, „nicht tanzen“: kein Tanzwunsch; das geht an die Gesten (gestik_anschluss: Ruhe). Gleiches Muster dort.
TANZ_AUS = re.compile(r"\b(hör|hoer|hören|hoeren)\w*\s+(doch\s+|mal\s+|bitte\s+|jetzt\s+)*auf\b.{0,15}\btanz|\b(nicht|kein\w*|nie)\b(\s+mehr)?\s+(\w+\s+)?tanz|\btanz\w*\s+(nicht|mehr nicht|aufhören|aufhoeren)\b|\bgenug getanzt\b|\bstop+\w*\s+danc|\bno more danc|\bdon'?t danc", re.I)
TANZ = re.compile(r"\btanz\w*|\bdance\b|\bnhảy\b|\bfeier mal\b|\blass uns feiern\b|\bmach\w* party\b|\bparty machen\b", re.I)
_WEG = re.compile(rf"\b(momo|hey|bitte|please|mal|mir|uns|me|us|doch|jetzt|now|wir|ich|du|lass|kannst|könntest|can you|could you|wieder|irgendeine|irgendwas|ein|eine|einen|das|den|die|der|a|an|on|was|etwas|"
                  rf"auf|bei|von soundcloud|im|aus dem|đi|nhé|some|{_VERB}|{_MWORT})\b", re.I)


_TITEL = re.compile(r"\b(?:spiel(?:e|st)?|play|put on)\b[\s,:]+(.+)", re.I)
_SC, _YT = r"so\w{1,3}[ -]?cloud", r"you[ -]?tube"
DIENST = re.compile(rf"\b(?:(?:von|auf|bei|aus|über|via|from|on|in)\s+)?(?:({_SC})|({_YT}))\b", re.I)
STANDARD = os.environ.get("MOMO_MUSIK_STANDARD", "chill mix")        # was läuft, wenn nur der Dienst genannt ist


def wunsch(text):
    """Was soll laufen? → {"art": "radio"|"titel"|"egal", "q": Suchbegriff} oder None, wenn der Satz keine Musik will.
    besten.“ suchte „Alles gut sollst Jazz am besten“. Darum: Eine genannte Richtung (Jazz, Rock …) gewinnt immer und geht
    ans Radio. Ein Titel wird nur gesucht, wenn er hinter „spiel …“/„play …“ steht; sonst läuft irgendeine Musik."""
    if not text or not AN.search(text): return None
    md = DIENST.search(text)
    if md:                                             # ein Dienst ist genannt: dort suchen, nie Radio
        dienst = "soundcloud" if md.group(1) else "youtube"
        t = DIENST.sub(" ", re.sub(r"[.!?„“\"]", " ", text))
        nach = re.search(r"\bnach\s+(.+)", t, re.I)
        t = nach.group(1) if nach and re.search(r"\bsuch\w*", text, re.I) else re.sub(r"^.*?\b(?:spiel(?:e|st)?|play|put on|such\w*|mach\w*)\b", " ", t, count=1, flags=re.I)
        t = re.sub(r"\b(an|aus|ab)?(machen|schalten|spielen|stellen|hören|starten)\b|\b(abspielen|laufen lassen|geht das|kannst du das|kann er das|schaffst du das|"
                   r"ist das möglich|möglich|gern|gerne|bitte|irgendwas|irgendetwas|was schönes|etwas schönes)\b", " ", t, flags=re.I)
        q = " ".join(w for w in _WEG.sub(" ", t).split() if len(w.strip("-?!.,")) > 1)
        q = re.sub(r"^(von|by|nach)\b\s*|\s+(an|von|nach)$", "", q, flags=re.I).strip(" ,-?!")
        w = {"art": "titel", "q": q if len(q) >= 2 else STANDARD, "dienst": dienst}
        if len(q) < 2: w["offen"] = True                # nur der Dienst genannt: Momo fragt nach der Musikrichtung
        elif ist_richtung(q) or re.search(r"\bplaylist\w*|\bmix\b|\bliste\b", text, re.I): w["liste"] = True     # Richtung: Playlisten vorschlagen
        if w.get("liste"): w["q"] = " ".join(re.sub(r"\b(playlist\w*|liste|listen)\b", " ", w["q"], flags=re.I).split()) or STANDARD
        return w
    t = text.lower()
    radio = bool(re.search(r"\bradio\b|\bsender\b", t))
    hat_von = bool(re.search(r"\b(von|by)\b\s+\w+", t))
    if not hat_von:
        for wort, tag in RICHTUNG.items():
            if re.search(rf"\b{re.escape(wort)}\w*", t): return {"art": "radio", "q": tag, "tag": True}
    m = _TITEL.search(re.sub(r"[.!?„“\"]", " ", text))
    rest = " ".join(_WEG.sub(" ", m.group(1)).split()) if m else ""
    rest = re.sub(r"^(von|by)\s+", "", rest, flags=re.I).strip(" ,-")
    rest = " ".join(w for w in rest.split() if len(w.strip("-")) > 1)            # Stotterer wie „K-k-k-“ fallen weg
    if rest.lower() in ("the", "in", "to", "it", "am besten", "gern", "gerne", "sollst", "soll"): rest = ""
    if radio:
        name = " ".join(_WEG.sub(" ", re.sub(r"[.,!?„“\"]", " ", text)).split())
        return {"art": "radio", "q": rest or name, "tag": False}
    if len(rest) >= 2: return {"art": "titel", "q": rest}
    return {"art": "egal", "q": ""}


def ist_richtung(q):
    """„Jazz“, „deutscher Schlager“, „ruhige Musik zum Arbeiten“: eine Musikrichtung oder Stimmung, kein bestimmter Titel."""
    t = (q or "").lower()
    if not t or re.search(r"\b(von|by|feat)\b", t): return False
    return bool(re.search(rf"\b({_RICHT}|schlager|metal|punk|reggae|soul|funk|blues|country|indie|elektro\w*|electro\w*|dance|disco|oldies|charts?|hits?|"
                          rf"kinderlieder|weihnacht\w*|entspann\w*|ruhig\w*|party\w*|arbeit\w*|lern\w*|schlaf\w*|\d0er|achtziger|neunziger|siebziger|k-?pop|v-?pop|nhạc\s*\w+)\b", t)) \
        and len(t.split()) <= 5


ZURUECK = re.compile(r"\b(vorige[rsn]?|vorherige[rsn]?|letzte[rsn]?)\b.{0,12}\b(lied|song|titel|track|stück)\b|\b(eins|einen|ein lied|einen titel) zurück\b|^\W*(momo\W+)?zurück\W*$|\bprevious\b", re.I)
NOCHMAL = re.compile(r"\b(noch ?mal|nochmal|wieder)\b.{0,12}\bvon vorne?\b|\b(das|den|dieses|diesen)\b.{0,12}\b(lied|song|titel)?\s*(noch ?mal|nochmal)\b|^\W*(momo\W+)?(noch ?mal|nochmal)( von vorne?)?\W*$", re.I)
WEITER_KURZ = re.compile(r"^\W*(momo\W+)?(weiter|vor|nächste[rs]?|skip|next)\W*$|\b(nächste[rsn]?|andere[rsn]?)\b.{0,12}\b(lied|song|titel|track|stück|sender)\b|\beins weiter\b", re.I)


def befehl(text, laeuft=False):
    """Musik-Befehl im Satz? → "an" | "aus" | "lauter" | "leiser" | "weiter" | "zurueck" | "nochmal" | "tanz" | None.
    Läuft Musik, zählen auch kurze Sätze wie „Stopp“ oder „Hör auf“ als „aus“, „weiter“/„zurück“ als vor und zurück."""
    if not text: return None
    if AUS.search(text) or (laeuft and AUS_KURZ.search(text)): return "aus"
    if laeuft and LAUTER.search(text): return "lauter"
    if laeuft and LEISER.search(text): return "leiser"
    if laeuft and ZURUECK.search(text) and len(text.split()) <= 7: return "zurueck"
    if laeuft and NOCHMAL.search(text) and len(text.split()) <= 7: return "nochmal"
    if laeuft and (WEITER.search(text) or WEITER_KURZ.search(text)) and len(text.split()) <= 6: return "weiter"
    if AN.search(text): return "an"
    if TANZ_AUS.search(text): return None
    if TANZ.search(text) and len(text.split()) <= 6: return "tanz"
    return None


# ------------------------------------------------------------------ Quellen
def _json(url, timeout=8):
    r = urllib.request.Request(url, headers={"User-Agent": "Momo/1.0 (Roboter, Koreva eG)"})
    return json.load(urllib.request.urlopen(r, timeout=timeout))


NETZ_KOPF = {"User-Agent": "Momo/1.0 (Roboter, Koreva eG)", "Icy-MetaData": "0", "Accept": "*/*"}
YTDLP = [sys.executable, "-m", "yt_dlp"]


# ------------------------------------------------------------------ welches ffmpeg?
# am Gerät: Das ffmpeg im Suchpfad des Jetson kennt weder Netz-Adressen noch MP3 oder AAC („Invalid data found
# when processing input“ nach genau 1 MB Strom: 62 s bei 128 kbit/s, 25 s bei 320 kbit/s) und scheitert bei Liedern von
# YouTube („Error opening output files“). Es ist ein abgespecktes ffmpeg, das vor dem vollständigen im Pfad liegt. Darum
# sucht Momo selbst das ffmpeg, das am meisten kann, und sagt im Protokoll, was welchem fehlt.
FF_KANDIDATEN = [os.environ.get("MOMO_FFMPEG", ""), "ffmpeg", "/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"]
FF_NOETIG = ("MP3", "AAC", "Rohton")              # ohne das läuft kein Radio
_FF = {}


def _ff_kann(pfad):
    """Was kann dieses ffmpeg? → (Version, Menge aus MP3, AAC, M4A, Opus, Ogg, FLAC, Rohton) oder None, wenn es nicht startet."""
    def lauf(*a):
        return subprocess.run([pfad, "-hide_banner", *a], capture_output=True, text=True, timeout=10).stdout
    try:
        v = (re.search(r"ffmpeg version (\S+)", subprocess.run([pfad, "-version"], capture_output=True, text=True, timeout=10).stdout) or [None, "?"])[1]
        dem = {n for z in lauf("-demuxers").splitlines() if re.match(r"\s*D[ E]?\s", z) for n in z.split()[1].split(",")}
        dec = {z.split()[1] for z in lauf("-decoders").splitlines() if re.match(r"\s*A[\w.]{5}\s", z)}
        mux = {n for z in lauf("-muxers").splitlines() if re.match(r"\s*[D ]?E\s", z) for n in z.split()[1].split(",")}
    except Exception:
        return None
    k = set()
    if "mp3" in dem and dec & {"mp3", "mp3float"}: k.add("MP3")
    if "aac" in dem and "aac" in dec: k.add("AAC")
    if "mov" in dem and "aac" in dec: k.add("M4A")
    if dem & {"matroska", "webm"} and dec & {"opus", "libopus"}: k.add("Opus")
    if "ogg" in dem and dec & {"vorbis", "libvorbis", "opus", "libopus"}: k.add("Ogg")
    if "flac" in dem and "flac" in dec: k.add("FLAC")
    if "f32le" in mux: k.add("Rohton")
    return v, k


def ffmpeg_wahl(neu=False):
    """→ (Pfad, fehlt): das ffmpeg, das am meisten kann; fehlt = was ihm fürs Radio fehlt ([] = alles da). Pfad None: keins da.
    Einmal je Programmlauf geprüft (drei kurze Aufrufe je Kandidat), das Ergebnis steht im Protokoll."""
    if _FF and not neu: return _FF["pfad"], _FF["fehlt"]
    import shutil
    kand = []
    for k in FF_KANDIDATEN:
        pf = shutil.which(k) if k and os.sep not in k else (k if k and os.path.isfile(k) and os.access(k, os.X_OK) else None)
        if pf and os.path.realpath(pf) not in [os.path.realpath(x) for x in kand]: kand.append(pf)
    try:
        import imageio_ffmpeg                             # vollständiges ffmpeg als Python-Paket (dienst_einrichten.sh)
        pf = imageio_ffmpeg.get_ffmpeg_exe()
        if pf and os.path.realpath(pf) not in [os.path.realpath(x) for x in kand]: kand.append(pf)
    except Exception:
        pass
    erg = [(pf, _ff_kann(pf)) for pf in kand]
    erg = [(pf, e) for pf, e in erg if e]
    for pf, (v, k) in erg:
        print(f"  Musik: ffmpeg {pf} (Version {v}) kann {', '.join(sorted(k)) or 'nichts davon'}" + (f"; es fehlt {', '.join(x for x in ('MP3', 'AAC', 'M4A', 'Opus', 'Rohton') if x not in k)}" if not {'MP3', 'AAC', 'M4A', 'Opus', 'Rohton'} <= k else ""), flush=True)
    if not erg:
        print("  Musik: kein ffmpeg auf dem Gerät gefunden (momo_update.sh --voll installiert es)", flush=True)
        _FF.update(pfad=None, fehlt=list(FF_NOETIG), kann=set()); return None, list(FF_NOETIG)
    pf, (v, k) = max(erg, key=lambda e: len(e[1][1]))
    fehlt = [x for x in FF_NOETIG if x not in k]
    if len(erg) > 1 or fehlt: print(f"  Musik: nehme {pf}" + (f" – es kann aber {', '.join(fehlt)} nicht: Radio bleibt stumm (momo_update.sh --voll installiert ein vollständiges ffmpeg)" if fehlt else ""), flush=True)
    _FF.update(pfad=pf, fehlt=fehlt, kann=k)
    return pf, fehlt


def _auf(url, timeout=12):
    return urllib.request.urlopen(urllib.request.Request(url, headers=NETZ_KOPF), timeout=timeout)


def _adressen(text, basis):
    """Adressen aus einer Senderliste (.m3u, .m3u8, .pls), bezogen auf die Adresse der Liste."""
    raus = []
    for z in text.splitlines():
        z = z.strip()
        if not z or z.startswith(("#", "[")): continue
        m = re.match(r"File\d+\s*=\s*(.+)", z, re.I)
        if m: z = m.group(1).strip()
        elif re.match(r"\w+\s*=", z) and "://" not in z.split("=", 1)[0]: continue      # Title1=…, Length1=…, NumberOfEntries=…
        raus.append(urllib.parse.urljoin(basis, z))
    return raus


def strom_lesen(url, schreiben, aus, tiefe=0):
    """Holt den Tonstrom von url und gibt ihn stückweise an schreiben(bytes). Senderlisten werden aufgelöst, Ströme in
    Stücken (HLS) der Reihe nach geholt. → True, wenn der Strom kein Ende hat (Radio), False bei einer Datei mit Ende."""
    with _auf(url) as r:
        hier = r.geturl(); typ = (r.headers.get("Content-Type") or "").lower(); pfad = urllib.parse.urlparse(hier).path.lower()
        if "mpegurl" in typ or "scpls" in typ or pfad.endswith((".m3u", ".m3u8", ".pls")):
            text = r.read(400000).decode("utf-8", "replace")
            if "#EXT-X-KEY" in text and "METHOD=NONE" not in text: raise OSError("verschlüsselter Strom (HLS mit Schlüssel)")
            adr = _adressen(text, hier)
            if not adr or tiefe > 3: raise OSError("Senderliste ohne brauchbare Adresse")
            if "#EXT-X-TARGETDURATION" in text or "#EXTINF" in text and "#EXT-X-MEDIA-SEQUENCE" in text:
                return _hls(hier, text, schreiben, aus)
            return strom_lesen(adr[0], schreiben, aus, tiefe + 1)          # Liste (oder HLS-Auswahl): erster Eintrag
        endlos = r.headers.get("Content-Length") is None
        while not aus.is_set():
            b = r.read(8192)
            if not b: break
            schreiben(b)
        return endlos


def _hls(url, text, schreiben, aus):
    """Strom in Stücken: Liste immer wieder lesen, neue Stücke der Reihe nach holen. → True bei laufendem Programm."""
    gesehen, leer, erst = set(), 0, True
    while not aus.is_set():
        m = re.search(r"#EXT-X-TARGETDURATION:(\d+)", text); dauer = float(m.group(1)) if m else 6.0
        fertig = "#EXT-X-ENDLIST" in text
        neu = [x for x in _adressen(text, url) if x not in gesehen]
        if erst and not fertig: gesehen.update(neu[:-3]); neu = neu[-3:]      # laufendes Programm: nahe an „jetzt“ einsteigen
        erst = False
        for x in neu:
            if aus.is_set(): return not fertig
            gesehen.add(x)
            with _auf(x) as r:
                while not aus.is_set():
                    b = r.read(16384)
                    if not b: break
                    schreiben(b)
        if fertig: return False
        leer = 0 if neu else leer + 1
        if leer > 12: raise OSError("Strom liefert keine neuen Stücke")
        if aus.wait(max(1.0, dauer / 2)): break
        with _auf(url) as r: text = r.read(400000).decode("utf-8", "replace")
    return True


def radio(q="", tag=False, n=6):
    """Sender suchen. → Liste (Name, Adresse), beliebteste zuerst. q leer: beliebte deutsche Sender."""
    p = {"hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": str(3 * n)}
    if tag: p.update(tag=q, countrycode="DE")
    elif q: p.update(name=q)
    else: p.update(countrycode="DE", tag="pop")
    for basis in RADIO_API:
        try:
            d = _json(f"{basis}/json/stations/search?{urllib.parse.urlencode(p)}")
            if not d and tag:                    # Richtung ohne deutschen Sender: weltweit
                p.pop("countrycode", None); d = _json(f"{basis}/json/stations/search?{urllib.parse.urlencode(p)}")
            raus = [(s.get("name", "").strip(), s.get("url_resolved") or s.get("url")) for s in d if (s.get("url_resolved") or s.get("url"))]
            gut, gesehen = [], set()
            for nm, u in raus:
                if not sender_name_ok(nm) or nm.lower() in gesehen: continue
                gesehen.add(nm.lower()); gut.append((nm, u))
            raus = (gut or raus)[:n]
            if raus: return raus
        except Exception as e:
            print("  Musik: Senderverzeichnis:", repr(e)[:100])
    return [] if q and not tag else list(RADIO_FEST)


ARCHIV_SUCHE = "https://archive.org/advancedsearch.php"
ARCHIV_SAMMLUNG = os.environ.get("MOMO_ARCHIV_SAMMLUNG", "netlabels")


def archiv(q, n=3, timeout=10):
    """Freie Musik (Creative Commons) aus dem Internet Archive nach Suchbegriff. → Liste (Name, direkte Adresse der MP3-Datei)."""
    if not q: return []
    worte = " ".join(re.findall(r"[\wäöüÄÖÜß]+", q))[:80]
    if not worte: return []
    frage = f"collection:{ARCHIV_SAMMLUNG} AND mediatype:audio AND licenseurl:*creativecommons* AND ({worte})"
    url = ARCHIV_SUCHE + "?" + urllib.parse.urlencode([("q", frage), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "creator"), ("sort[]", "downloads desc"),
                                                        ("rows", str(n + 2)), ("output", "json")])
    raus, t0 = [], time.monotonic()
    try:
        docs = (_json(url, timeout).get("response") or {}).get("docs") or []
        for d in docs:
            if len(raus) >= n: break
            ident = d.get("identifier")
            if not ident or not re.fullmatch(r"[\w.\-]{1,100}", ident): continue
            dateien = (_json("https://archive.org/metadata/" + ident, timeout).get("files")) or []
            mp3 = [f for f in dateien if f.get("format") in ("VBR MP3", "MP3", "128Kbps MP3", "64Kbps MP3") and str(f.get("name", "")).lower().endswith(".mp3")]
            if not mp3: continue
            f = mp3[0]
            wer = d.get("creator"); wer = wer[0] if isinstance(wer, list) and wer else wer
            name = " – ".join(x for x in (str(f.get("title") or d.get("title") or ident), str(wer or "")) if x)
            raus.append((name[:120], f"https://archive.org/download/{ident}/" + urllib.parse.quote(str(f["name"]))))
    except Exception as e:
        print("  Musik: Internet Archive:", repr(e)[:120])
    print(f"  Musik: Internet Archive: {len(raus)} Stück(e) zu „{worte}“ in {time.monotonic() - t0:.1f} s", flush=True)
    return raus


def titel(q, n=3, timeout=40, dienst=None):
    """Lied nach Name über yt-dlp (SoundCloud oder YouTube). → Liste (Name, „ytdl:“ + Adresse der Seite des Liedes).
    dienst: der Dienst, den der Mensch genannt hat; er wird zuerst gefragt."""
    if not q: return []
    quellen = [x.strip() for x in QUELLE.split(",") if x.strip() in ("soundcloud", "youtube")]
    if dienst in ("soundcloud", "youtube"): quellen = [dienst] + [x for x in quellen if x != dienst]
    for quelle in quellen:
        raus = _titel(q, quelle, n, timeout)
        if raus: return raus
    if "archiv" in [x.strip() for x in QUELLE.split(",")] and dienst not in ("soundcloud", "youtube"):      # freie Musik, ohne yt-dlp
        return archiv(q, n)
    return []


def _titel(q, quelle, n, timeout):
    suche = ("scsearch" if quelle == "soundcloud" else "ytsearch") + f"{n}:{q}"
    try:
        r = subprocess.run(YTDLP + ["--no-playlist", "--no-warnings", "-q", "-f", "bestaudio/best",
                            "--print", "%(title)s\t%(uploader)s\t%(webpage_url)s", suche], capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        print("  Musik: yt-dlp:", repr(e)[:120]); return []
    raus = []
    for z in r.stdout.splitlines():
        t = z.split("\t")
        if len(t) == 3 and t[2].startswith("http"): raus.append((t[0].strip(), "ytdl:" + t[2].strip()))    # yt-dlp lädt beim Abspielen
    if not raus and r.stderr.strip(): print("  Musik: yt-dlp:", r.stderr.strip().splitlines()[-1][:160])
    return raus


def playlisten(q, dienst="youtube", n=6, timeout=40):
    """Playlisten (YouTube) oder lange Mixe (SoundCloud) zu einer Musikrichtung. → Liste (Name, „ytdl:“ + Adresse, Art, Anzahl Titel);
    Art „liste“ = Playlist (eintraege() holt die Titel), „titel“ = ein langes Stück.
    YouTube: Suchseite mit dem Filter „Playlist“ (sp=EgIQAw==), flach gelesen. Im Container nicht prüfbar (kein Netz zu
    YouTube): MESSEN am Gerät, Zeile „Musik: n Playlisten in x s“ im Protokoll. SoundCloud: Suche nach „<Richtung> mix“,
    weil yt-dlp dort nur Einzelstücke sucht (Annahme E-3: Mixe statt Playlisten)."""
    if not q: return []
    t0 = time.monotonic()
    if dienst == "soundcloud":
        raus = [(n_, u, "titel", 1) for n_, u in _titel(q + " mix", "soundcloud", n, timeout)]
    else:
        url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": q + " playlist", "sp": "EgIQAw=="})
        try:
            r = subprocess.run(YTDLP + ["--flat-playlist", "--playlist-end", str(n * 2), "--no-warnings", "-q",
                                "--print", "%(title)s\t%(url)s\t%(playlist_count,n_entries|0)s", url], capture_output=True, text=True, timeout=timeout)
        except Exception as e:
            print("  Musik: yt-dlp:", repr(e)[:120]); return []
        raus, schon = [], set()
        for z in r.stdout.splitlines():
            t = z.split("\t")
            if len(t) < 2 or not t[1].startswith("http") or "list=" not in t[1] or t[0].strip() in ("", "NA") or t[1] in schon: continue
            schon.add(t[1])
            try: anz = int(t[2]) if len(t) > 2 else 0
            except ValueError: anz = 0
            raus.append((t[0].strip(), "ytdl:" + t[1].strip(), "liste", anz))
        if not raus and r.stderr.strip(): print("  Musik: yt-dlp:", r.stderr.strip().splitlines()[-1][:160])
        raus = raus[:n]
    print(f"  Musik: {len(raus)} {'Mixe' if dienst == 'soundcloud' else 'Playlisten'} zu {q!r} auf {dienst} in {time.monotonic() - t0:.1f} s", flush=True)
    return raus


def eintraege(adresse, n=50, timeout=40):
    """Die Titel einer Playlist. → Liste (Name, „ytdl:“ + Adresse, „titel“). MESSEN am Gerät wie playlisten()."""
    url = adresse[5:] if adresse.startswith("ytdl:") else adresse
    try:
        r = subprocess.run(YTDLP + ["--flat-playlist", "--playlist-end", str(n), "--no-warnings", "-q", "--print", "%(title)s\t%(url)s", url],
                           capture_output=True, text=True, timeout=timeout)
    except Exception as e:
        print("  Musik: yt-dlp:", repr(e)[:120]); return []
    raus = []
    for z in r.stdout.splitlines():
        t = z.split("\t")
        if len(t) == 2 and t[1].startswith("http") and t[0].strip() not in ("", "NA", "[Private video]", "[Deleted video]"): raus.append((t[0].strip(), "ytdl:" + t[1].strip(), "titel"))
    if not raus and r.stderr.strip(): print("  Musik: yt-dlp:", r.stderr.strip().splitlines()[-1][:160])
    return raus


def lokal(q=""):
    """Eigene Dateien. q leer: alle (gemischt). → Liste (Name, Pfad)."""
    alle = [f for e in ("mp3", "flac", "ogg", "m4a", "wav", "opus") for f in glob.glob(os.path.join(ORDNER, "**", f"*.{e}"), recursive=True)]
    name = lambda f: re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(f))[0]).strip()
    if not q:
        import random
        random.shuffle(alle); return [(name(f), f) for f in alle]
    w = set(re.findall(r"\w+", q.lower()))
    def punkte(f):
        nw = set(re.findall(r"\w+", name(f).lower()))
        return len(w & nw) / max(1, len(w)) + 0.3 * difflib.SequenceMatcher(None, q.lower(), name(f).lower()).ratio()
    gut = sorted(((punkte(f), f) for f in alle), reverse=True)
    return [(name(f), f) for p, f in gut if p >= 0.6]


def finden(w):
    """Wunsch (aus wunsch()) → Liste (Name, Adresse, Art), beste zuerst. Leer, wenn nichts gefunden."""
    if w["art"] == "radio":
        return [(n, u, "radio") for n, u in radio(w["q"], w.get("tag", False))]
    if w["art"] == "titel":
        l = [] if w.get("dienst") else [(n, u, "lokal") for n, u in lokal(w["q"])]
        return l or [(n, u, "titel") for n, u in titel(w["q"], dienst=w.get("dienst"))]
    l = lokal()
    return [(n, u, "lokal") for n, u in l] if l else [(n, u, "radio") for n, u in radio()]


def sender_name_ok(name):
    """Ein Sendername, den man ansagen kann: kurz, beginnt mit Buchstabe oder Ziffer, keine Aufzählung von Stilen."""
    n = (name or "").strip()
    return bool(n) and len(n) <= 34 and n[0].isalnum() and "@" not in n and n.count(",") <= 1 and n.count(" - ") <= 1 and n.count("&") <= 1


_BUCHSTABE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "Ah Beh Zeh Deh Eh Eff Geh Hah Ih Jott Kah Ell Emm Enn Oh Peh Kuh Err Ess Teh Uh Vau Weh Iks Ypsilon Zett".split()))
_ZAHL = "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split()
_JAHRZEHNT = {"50": "Fünfziger", "60": "Sechziger", "70": "Siebziger", "80": "Achtziger", "90": "Neunziger", "00": "Nuller", "2000": "Zweitausender", "10": "Zehner", "2010": "Zehner"}
_KUERZEL_MIT_VOKAL = {"ARD", "ORF", "UKW", "EDM", "USA", "AC", "OE", "OK", "UK", "EU"}


def sprechbar(name):
    """Sender- oder Liedname so, dass die Stimme ihn sagen kann („Radionamen werden nicht korrekt
    oder kryptisch ausgesprochen“; angesagt wurden „SWR3“, „80s80s Radio“, „TOP 100 DJ CHARTS - DJ REMIX &“).
    Nur der Teil vor dem ersten Trenner; Abkürzungen buchstabiert („SWR3“ → „Ess Weh Err drei“), Jahrzehnte als Wort
    („80s80s Radio“ → „Achtziger Radio“), kleine Zahlen als Wort, GROSS geschriebene Wörter normal."""
    n = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", name or "")
    n = re.sub(r"\s+(?:vs\.?|feat\.?|ft\.?|x)\s+.*$", "", n.strip(" #-–|"), flags=re.I)          # „… vs …“, „… feat. …“: nur der erste
    teile = [t.strip() for t in re.split(r"\s[-–—|/•·]+\s|\s*[|•·@#]\s*|//|:\s|,\s", n) if t.strip()]
    # „Queen - Bohemian Rhapsody“ bleibt ganz (Künstler, Titel); längere Ketten sind Beiwerk: nur der erste Teil
    n = ", ".join(teile) if len(teile) == 2 and len(n) <= 60 else (teile[0] if teile else "")
    n = n.replace("&", " und ")
    n = re.sub(r"\b(\d{2,4})(?:s|er)\b|(?<![\d.])(\d0)s(?=\d|\b)", lambda m: " " + _JAHRZEHNT.get(m.group(1) or m.group(2), (m.group(1) or m.group(2)) + "er") + " ", n, flags=re.I)
    n = re.sub(r"(?<=[A-Za-zÄÖÜäöüß])(?=\d)|(?<=\d)(?=[A-Za-zÄÖÜäöüß])", " ", n)                  # SWR3 → SWR 3, 1LIVE → 1 LIVE
    n = re.sub(r"(?<=[a-zäöüß])(?=[A-ZÄÖÜ]{2,}\b)", " ", n)                                       # bigFM → big FM
    n = re.sub(r"[^\w\s\-'.,äöüÄÖÜß]", " ", n)
    raus = []
    for w in n.split():
        kern, komma = w.strip(".,-'"), "," if w.endswith(",") else ""
        if not kern: continue
        if kern.isdigit():
            raus.append(_ZAHL[int(kern)] if len(kern) <= 2 and int(kern) <= 12 else kern)
        elif kern.isupper() and kern.isalpha() and len(kern) <= 5 and (kern in _KUERZEL_MIT_VOKAL or not re.search(r"[AEIOUÄÖÜY]", kern)):
            raus.append(" ".join(_BUCHSTABE.get(c, c) for c in kern))                             # SWR, NDR, RTL, FM, DJ
        elif kern.isupper() and len(kern) >= 3:
            raus.append(kern.capitalize() + komma)                                                 # LIVE → Live, CHARTS → Charts
        else:
            raus.append(w.strip("-"))
        if len(raus) >= 2 and raus[-1].lower() == raus[-2].lower(): raus.pop()                     # Achtziger Achtziger → Achtziger
    return " ".join(raus[:8]).strip(" -,.") or "Musik"


# ------------------------------------------------------------------ Takt
def ausgabe_verzug():
    """Wie viel später der geschriebene Ton zu hören ist: aus der laufenden Messung der Echo-Unterdrückung (Verzug Schreiben → Mikrofon,
    minus 30 ms Mikrofonweg), wenn sie plausibel ist; sonst ALSA_VERZUG."""
    try:
        v = (echo.stand() or {}).get("verzug_ms") if echo is not None else None
        if v is not None and 150 <= v <= 1200: return v / 1000.0 - 0.03
    except Exception: pass
    return ALSA_VERZUG


class Takt:
    """Schlagabstand und nächster Schlag aus dem laufenden Ton. fuettern(x, t): x float32 bei RATE, t = Zeitpunkt
    (time.monotonic), zu dem das Ende von x zu hören ist."""
    HOP, FENSTER, SEK = 512, 1024, 8.0
    BEREICH = (60.0 / 180, 60.0 / 80)           # Schlagabstand 0,33 … 0,75 s

    def __init__(self, rate=None):
        self.rate = rate or RATE                    # auch Musik im Raum über das Mikrofon (16 kHz)
        self.rest = np.zeros(0, np.float32)
        self.alt = np.zeros(self.FENSTER - self.HOP, np.float32)
        self.e_vor = None
        self.n = int(self.SEK * self.rate / self.HOP)
        self.anstieg = np.zeros(self.n, np.float32)
        self.t_ende, self.gefuellt, self.seit = 0.0, 0, 0
        self.periode, self.naechster, self.sicher = 0.5, 0.0, 0.0
        self.fenster = np.hanning(self.FENSTER).astype(np.float32)
        self.tief = max(2, int(200 * self.FENSTER / self.rate))       # Bins bis 200 Hz

    def fuettern(self, x, t):
        self.rest = np.concatenate([self.rest, x])
        neu = []
        while len(self.rest) >= self.HOP:
            st, self.rest = self.rest[:self.HOP], self.rest[self.HOP:]
            w = np.concatenate([self.alt, st]); self.alt = w[self.HOP:]
            s = np.abs(np.fft.rfft(w * self.fenster)[:self.tief + 1]) ** 2
            e = float(np.log1p(1000.0 * s[1:].sum()))
            neu.append(max(0.0, e - self.e_vor) if self.e_vor is not None else 0.0); self.e_vor = e
        if not neu: return
        k = len(neu)
        self.anstieg = np.concatenate([self.anstieg[k:], np.asarray(neu, np.float32)]) if k < self.n else np.asarray(neu[-self.n:], np.float32)
        self.t_ende = t - len(self.rest) / self.rate
        self.gefuellt = min(self.n, self.gefuellt + k); self.seit += k
        if self.gefuellt >= self.n // 2 and self.seit * self.HOP / self.rate >= 1.0:
            self.seit = 0; self._schaetzen()

    def _schaetzen(self):
        a = self.anstieg[-self.gefuellt:].astype(np.float64)
        a = a - a.mean()
        if a.std() < 1e-6: self.sicher = 0.0; return
        hz = self.rate / self.HOP
        lo, hi = int(self.BEREICH[0] * hz), int(self.BEREICH[1] * hz)
        ac = np.array([float(np.dot(a[:-l], a[l:])) / (len(a) - l) for l in range(lo, hi + 1)])
        lags = np.arange(lo, hi + 1)
        # leichte Vorliebe für rund 120 Schläge je Minute, damit er nicht zwischen halbem und doppeltem Tempo springt
        gew = np.exp(-0.5 * (np.log2(lags / hz / 0.5) / 0.6) ** 2)
        i = int(np.argmax(ac * gew)); L = int(lags[i])
        self.sicher = float(ac[i] / (a.var() + 1e-9))
        if self.sicher < 0.08: return
        # Schlagabstand feiner als ein Rechenschritt (21 ms) – Spitze
        # der Autokorrelation mit einer Parabel durch die Nachbarn; Lage des Schlags als Phase über alle Anstiege (statt ganzzahligem Falten).
        # Simulation sim_tanz: bisher bei 110–124 je Minute 60 ms Versatz, weil 491 statt 484 ms Abstand das Falten über 8 s verschmiert.
        Lf = float(L)
        if 0 < i < len(ac) - 1:
            y0, y1, y2 = ac[i - 1], ac[i], ac[i + 1]
            nenner = y0 - 2 * y1 + y2
            if nenner < 0: Lf = L + float(np.clip(0.5 * (y0 - y2) / nenner, -0.5, 0.5))
        roh = self.anstieg[-self.gefuellt:].astype(np.float64)
        idx = np.arange(len(roh))
        phase = float(np.angle(np.sum(roh * np.exp(-2j * np.pi * idx / Lf))))     # Lage des Schlags im Raster Lf (Bogenmaß)
        lage = ((-phase) % (2 * np.pi)) / (2 * np.pi) * Lf                         # Spitzen bei n0 + k·Lf ergeben die Phase −2π·n0/Lf
        letzter = lage + np.floor((len(roh) - 1 - lage) / Lf) * Lf                # Index (Bruchteil) des letzten Schlags
        t_letzter = self.t_ende - (len(roh) - 1 - letzter) / hz - TAKT_ANSTIEG_S
        self.periode = Lf / hz
        self.naechster = t_letzter + self.periode

    def schlag_nach(self, jetzt):
        """Zeitpunkt des nächsten Schlags nach jetzt (auch wenn seit der letzten Schätzung Zeit vergangen ist)."""
        if self.naechster <= 0: return jetzt + self.periode
        k = max(0, int(np.ceil((jetzt - self.naechster) / self.periode)))
        return self.naechster + k * self.periode


# ------------------------------------------------------------------ Spieler
class Musik:
    def __init__(self, stimme=None, spricht=None, ereignis=None, beat=None, spielt=None, ende=None, geraet=GERAET, aplay=None, bereit=None):
        """stimme: Stimme-Objekt (Sperre ausgabe, Ereignis bitte); spricht: Ereignis „Momo spricht“; beat(i, periode, sicher):
        im Takt; spielt(an): Ton an/aus (für das Hören); ende(grund): Lied zu Ende oder Fehler; aplay: Befehl für Tests."""
        self.sperre = getattr(stimme, "ausgabe", None) or threading.Lock()
        if stimme is not None and getattr(stimme, "bitte", None) is None:
            try: stimme.bitte = threading.Event()
            except Exception: pass
        self.bitte = getattr(stimme, "bitte", None) or threading.Event()
        self.spricht, self.E, self.beat, self.spielt_cb, self.ende_cb = spricht, ereignis or (lambda *a: None), beat, spielt, ende
        self.bereit_cb = bereit                            # bereit(titel): der erste Ton ist da, gleich geht es los (Ansage erst jetzt, Soll S-M6)
        self.aplay = aplay or ["aplay", "-q", "-D", geraet, "-B", "200000", "-t", "raw", "-f", "FLOAT_LE", "-r", str(RATE), "-c", "1"]
        self.pegel = PEGEL
        self.aus = threading.Event()
        self.faden = self.tanzfaden = None
        self.pause_bis, self.titel, self.art, self.liste, self.pos = 0.0, "", "", [], 0
        self.takt = Takt()
        self.ton = False

    @property
    def laeuft(self): return bool(self.faden and self.faden.is_alive())

    def start(self, liste, pos=0):
        """liste: [(Name, Adresse, Art)]; spielt den Eintrag pos. → Name."""
        self.stopp(still=True)
        self.liste, self.pos = list(liste), pos
        self.titel, url, self.art = self.liste[pos]
        self.aus = threading.Event(); self.takt = Takt(); self.pause_bis = 0.0
        self.faden = threading.Thread(target=self._lauf, args=(url, self.aus), daemon=True); self.faden.start()
        self.tanzfaden = threading.Thread(target=self._tanz, args=(self.aus,), daemon=True); self.tanzfaden.start()
        self.E("info", f"Musik: {self.titel} ({self.art})"); print(f"  Musik an: {self.titel} ({self.art})", flush=True)
        return self.titel

    def weiter(self, rundum=True):
        """Nächster Eintrag. rundum=False: am Ende der Liste ist Schluss (→ None, es läuft weiter, was läuft)."""
        if not self.liste: return None
        if not rundum and self.pos + 1 >= len(self.liste): return None
        return self.start(self.liste, (self.pos + 1) % len(self.liste))

    def zurueck(self):
        if not self.liste: return None
        return self.start(self.liste, max(0, self.pos - 1))

    def nochmal(self):
        if not self.liste: return None
        return self.start(self.liste, self.pos)

    def stand(self):
        """Für das Dashboard: was läuft, an welcher Stelle der Liste."""
        return {"laeuft": self.laeuft, "ton": bool(self.ton), "titel": self.titel, "art": self.art, "pos": self.pos + 1 if self.liste else 0, "n": len(self.liste),
                "liste": getattr(self, "liste_name", "")}

    def stopp(self, still=False):
        war = self.laeuft
        self.aus.set()
        if self.faden and self.faden is not threading.current_thread(): self.faden.join(timeout=2.0)
        if war and not still: print("  Musik aus", flush=True); self.E("info", "Musik aus")
        return war

    def pause(self, s=8.0):
        """Ton für s Sekunden aus (jemand hat „Momo“ gerufen: zuhören). Danach geht es von selbst weiter."""
        self.pause_bis = max(self.pause_bis, time.monotonic() + s)

    def leiser_kurz(self, s=5.0, faktor=0.25):
        """Für s Sekunden leiser (Vorgabe: ein Viertel): Momo glaubt, seinen Namen gehört zu haben, und lauscht. Die Musik
        die Musik 8 s weg). Erst wenn wirklich jemand etwas von ihm will, wird sie mit pause() still.
        faktor: wie leise."""
        self.leise_faktor = float(min(1.0, max(0.0, faktor)))
        self.leise_bis = max(getattr(self, "leise_bis", 0.0), time.monotonic() + s)

    def lauter(self, f=1.4):
        self.pegel = float(min(1.0, max(0.08, self.pegel * f))); return self.pegel

    def _ton(self, an):
        if an != self.ton:
            self.ton = an
            if self.spielt_cb:
                try: self.spielt_cb(an)
                except Exception: pass

    def _lauf(self, url, aus):
        # ffmpeg wandelt nur noch um (beliebiges Tonformat → 24 kHz mono). Was aus dem Netz kommt, holt Momo selbst
        # (strom_lesen) oder yt-dlp und schiebt es über die Leitung hinein; eigene Dateien liest ffmpeg direkt.
        netz, lader, netz_fehler = url.startswith(("http://", "https://")), None, [""]
        ffp, ff_fehlt = ffmpeg_wahl()
        if ffp is None or (ff_fehlt and (netz or url.startswith("ytdl:"))):
            print(f"  Musik: kein Ton – auf dem Gerät fehlt ein ffmpeg, das {', '.join(ff_fehlt)} kann", flush=True)
            if self.ende_cb: self.ende_cb("ffmpeg")
            return
        # Über die Leitung: kurze Analyse am Anfang. Sonst wartet ffmpeg bei manchen Formaten auf mehr Daten, bevor der erste
        # Ton kommt (im Container gemessen: WAV ohne diese Angaben kein Ton, solange die Leitung offen ist; mit: nach 0,05 s).
        cmd = [ffp, "-loglevel", "error"] + (["-nostdin", "-i", url] if not (netz or url.startswith("ytdl:"))
                                                  else ["-probesize", "131072", "-analyzeduration", "1000000", "-i", "pipe:0"]) \
              + ["-vn", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"]
        try:
            if url.startswith("ytdl:"):
                lader = subprocess.Popen(YTDLP + ["-q", "--no-warnings", "--no-playlist", "-f", ("bestaudio/best" if "Opus" in _FF.get("kann", ()) else "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/best"), "-o", "-", url[5:]],
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                ff = subprocess.Popen(cmd, stdin=lader.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                lader.stdout.close()                       # ffmpeg hält jetzt das Lese-Ende; endet ffmpeg, endet auch yt-dlp
            else:
                ff = subprocess.Popen(cmd, stdin=subprocess.PIPE if netz else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except Exception as e:
            print("  Musik: ffmpeg oder yt-dlp fehlt oder startet nicht:", repr(e)[:100])
            if self.ende_cb: self.ende_cb("fehler")
            return

        def holen():                                       # eigener Faden: Netz → ffmpeg. Radio reißt ab und zu ab: neu verbinden
            ohne = 0
            while not aus.is_set() and ohne < 4:
                n = [0]
                def rein(b): ff.stdin.write(b); n[0] += len(b)
                try:
                    endlos = strom_lesen(url, rein, aus)
                    if not endlos: break                   # Datei mit Ende: fertig
                except (BrokenPipeError, ValueError): break    # ffmpeg ist beendet (Musik aus)
                except Exception as e: netz_fehler[0] = f"{type(e).__name__}: {str(e)[:120]}"
                ohne = 0 if n[0] > 65536 else ohne + 1
                aus.wait(1.0)
            try: ff.stdin.close()
            except Exception: pass
        if netz: threading.Thread(target=holen, daemon=True).start()
        ap, hat, grund, rms, geschrieben, angesagt = None, False, "ende", ZIEL_RMS, 0, False
        wartet = None                                      # gelesenes Stück, solange Momo noch spricht (geht nicht verloren)
        # Eigener Lesefaden mit Puffer: Bisher las die Schleife in einer Pause (Momo spricht,
        # hört zu) nichts mehr von ffmpeg. Dann stand die ganze Kette bis zum Anbieter still, und der trennte nach einigen Sekunden die
        # Verbindung: der Titel war nach der Pause zu Ende. Jetzt wird weiter geladen (bis PUFFER_S Ton), nach der Pause geht es an
        # derselben Stelle weiter.
        import queue
        vorrat = queue.Queue(maxsize=max(4, PUFFER_S * RATE // BLOCK))
        def lesen():
            while not aus.is_set():
                try: b = ff.stdout.read(BLOCK * 4)
                except Exception: b = b""
                while not aus.is_set():
                    try: vorrat.put(b, timeout=0.25); break
                    except queue.Full: pass
                if not b: return
        threading.Thread(target=lesen, daemon=True).start()
        t_los, stumm_zu_lang = time.monotonic(), [False]
        def waechter():
            while not aus.is_set() and geschrieben == 0:
                if time.monotonic() - t_los > (WARTEN_TITEL_S if lader is not None else WARTEN_S) and ff.poll() is None:
                    stumm_zu_lang[0] = True
                    try: ff.kill()
                    except Exception: pass
                    return
                time.sleep(0.25)
        threading.Thread(target=waechter, daemon=True).start()

        def zu():
            nonlocal ap, hat
            if ap is not None:
                try: ap.stdin.close()
                except Exception: pass
                try: ap.terminate(); ap.wait(timeout=1)
                except Exception:
                    try: ap.kill(); ap.wait(timeout=1)
                    except Exception: pass
                ap = None
            if hat: self.sperre.release(); hat = False
            self._ton(False)
        try:
            while not aus.is_set():
                if self.bitte.is_set() or time.monotonic() < self.pause_bis or (self.spricht is not None and self.spricht.is_set()):
                    zu(); time.sleep(0.05); continue
                if wartet is not None: roh, wartet = wartet, None
                else:
                    try: roh = vorrat.get(timeout=0.25)
                    except queue.Empty: continue
                if not roh:
                    kurz = lambda t: " / ".join(z.strip() for z in t.splitlines()[-3:] if z.strip())[:300]
                    fehler = kurz((ff.stderr.read() or b"").decode("utf-8", "replace").strip())
                    if lader is not None:                   # yt-dlp: sein Fehler erklärt meist mehr als der von ffmpeg
                        try:
                            try: lader.wait(timeout=2)
                            except Exception: lader.kill()
                            fl = kurz((lader.stderr.read() or b"").decode("utf-8", "replace").strip())
                            if fl: fehler = f"yt-dlp: {fl}" + (f" | ffmpeg: {fehler}" if fehler else "")
                        except Exception: pass
                    if geschrieben < RATE * 2:
                        grund = "fehler"
                        if stumm_zu_lang[0]: fehler = f"nach {WARTEN_TITEL_S if lader is not None else WARTEN_S} s noch kein Ton, abgebrochen" + (f" ({fehler})" if fehler else "")
                        print("  Musik: kein Ton –", netz_fehler[0] or fehler or "Strom leer", flush=True)
                    else:                                  # mit Grund ins Protokoll: ein Abriss mitten im Titel stand bisher nirgends
                        s_ = geschrieben / RATE
                        was = netz_fehler[0] or fehler
                        print(f"  Musik: {self.titel} zu Ende nach {s_ // 60:.0f}:{s_ % 60:02.0f} min" + (f" – abgerissen: {was}" if was else ""), flush=True)
                        self.E("musik", f"zu Ende nach {s_ // 60:.0f}:{s_ % 60:02.0f} min" + (f" (abgerissen: {was[:80]})" if was else ""))
                    break
                if not angesagt:
                    angesagt = True                        # sagte „Hier kommt …“, und dann kam nichts)
                    if self.bereit_cb:
                        wartet = roh
                        try: self.bereit_cb(self.titel)
                        except Exception as e: print("  Musik:", repr(e)[:100])
                        t_los = time.monotonic(); continue
                if ap is None:                             # Tongerät erst öffnen, wenn wirklich Ton da ist: sonst blockiert ein
                    if not self.sperre.acquire(timeout=0.2): wartet = roh; continue   # Fehlstart das Gerät für Momos nächsten Satz („Device or resource busy“)
                    hat = True
                    ap = subprocess.Popen(self.aplay, stdin=subprocess.PIPE); self._ton(True)
                x = np.frombuffer(roh[:len(roh) // 4 * 4], np.float32)
                rms = 0.98 * rms + 0.02 * float(np.sqrt(np.mean(x * x)) + 1e-6)
                self.takt.fuettern(x, time.monotonic() + ausgabe_verzug())
                y = np.clip(x * (self.pegel * (getattr(self, "leise_faktor", 0.25) if time.monotonic() < getattr(self, "leise_bis", 0.0) else 1.0) * min(4.0, ZIEL_RMS / rms)), -1.0, 1.0).astype(np.float32)
                if echo is not None: echo.fuettern(y, time.monotonic())      # was jetzt gespielt wird, zieht das Hören aus dem Mikrofon ab
                try: ap.stdin.write(y.tobytes()); ap.stdin.flush()
                except (BrokenPipeError, OSError):
                    zu(); time.sleep(0.2); continue
                geschrieben += len(x)
        finally:
            # Lied von selbst zu Ende: was schon auf dem Weg zum Tongerät ist, noch ausspielen (bisher fehlte der Schluss, rund 0,7 s)
            if ap is not None and not aus.is_set():
                try: ap.stdin.close(); ap.wait(timeout=3)
                except Exception: pass
            zu()
            try: ff.kill()
            except Exception: pass
            if lader is not None:
                try: lader.kill()
                except Exception: pass
            fertig = not aus.is_set()
            aus.set()
            if fertig and self.ende_cb:
                try: self.ende_cb(grund)
                except Exception as e: print("  Musik:", repr(e)[:100])

    def _tanz(self, aus):
        """Ruft beat(i, periode, sicher) auf jedem Schlag, solange Ton läuft – so früh, dass die Antennen ihre Stellung AUF dem Schlag
        erreichen: Vorlauf = Fahrzeit der Bewegung (85 % der weichen Kurve) + Weg zum Servo."""
        i = 0
        while not aus.is_set():
            if not self.ton or self.beat is None:
                time.sleep(0.1); continue
            fahrt = max(0.12, min(0.3, self.takt.periode * 0.5))            # wie antennen.tanzschritt
            vor = 0.85 * fahrt + TANZ_VORLAUF_S
            t = self.takt.schlag_nach(time.monotonic() + vor + 0.02) - vor
            if aus.wait(max(0.0, t - time.monotonic())): break
            if not self.ton: continue
            try: self.beat(i, self.takt.periode, self.takt.sicher)
            except Exception as e: print("  Tanz:", repr(e)[:100])
            i += 1
            time.sleep(min(0.15, self.takt.periode / 3))            # nicht zweimal auf denselben Schlag


if __name__ == "__main__":                      # Takt einer Datei zeigen, ohne etwas abzuspielen
    ff = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", sys.argv[1], "-vn", "-f", "f32le", "-ac", "1", "-ar", str(RATE), "-"],
                        capture_output=True)
    x = np.frombuffer(ff.stdout, np.float32); tk = Takt()
    for k in range(0, len(x) - BLOCK, BLOCK):
        tk.fuettern(x[k:k + BLOCK], (k + BLOCK) / RATE)
        if k % (RATE * 2) == 0 and k: print(f"{k / RATE:5.0f} s  Schlagabstand {tk.periode:.3f} s = {60 / tk.periode:5.1f} je Minute, sicher {tk.sicher:.2f}")
