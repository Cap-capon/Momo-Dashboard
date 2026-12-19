#!/usr/bin/env python3
"""sehen.py – Momo findet Gesichter, schaut die Person an und erkennt Menschen wieder, die er kennengelernt hat.

Alles auf der CPU (kein GPU-Speicher neben Qwen3, Whisper und der Stimme), Modelle aus dem OpenCV-Zoo:
  YuNet  face_detection_yunet_2023mar.onnx    (0,2 MB)  Gesicht finden, 5 Merkpunkte
  SFace  face_recognition_sface_2021dec.onnx  (39 MB)   Gesicht ausrichten (112×112) → Merkmal (128 Zahlen)
Bild kommt aus kamera_live (MJPG von v4l2-ctl).

Wiedererkennen: Merkmal des größten Gesichts ≈ 1,5× pro Sekunde, Vergleich (Kosinus) mit den gespeicherten Merkmalen.
  Gleich, wenn ≥ GLEICH (OpenCV-Zoo empfiehlt 0,363 für SFace), zweimal hintereinander dieselbe Person.
  Unbekannt, wenn dreimal hintereinander < FREMD.
Gespeichert wird nur mit Einwilligung (Werkzeug kennenlernen in gespraech.py) und nur das Merkmal, nie ein Bild:
  Tabelle personen in /opt/momo/gedaechtnis/momo.db (bleibt auf dem Roboter). Gäste-Modus: Wiedererkennen aus.

Ausgabe:
  - Blick: {"t":"gaze","x":…,"y":…} an das Display (x, y in −1…1), solange ein Gesicht da ist
  - SICHT["gesicht"] (Mitte, Größe, Zeit), SICHT["person"] (Name | "?" unbekannt | None noch unsicher)
  - Rückruf neu(): sofort, wenn ein Gesicht auftaucht (weckt Momo)
  - Rückruf erkannt(name | None): einmal je Begegnung, sobald klar ist, wer es ist (None = unbekannt)
  - Rückruf bewegung(x, y): Bewegung im Bild ohne Gesicht (Blick geht hin; weckt Momo halb), höchstens alle 2 s
  - Ohne Gesicht seit 10 s: höchstens ≈ 8 Auswertungen pro Sekunde (spart CPU und Akku)
  - Mehrere Gesichter: Momo bleibt bei der Person, die er anschaut; die anderen stehen in SICHT["andere"] (Namen, Zahl Fremder)
  - SICHT["ausdruck"]: Gesichtsausdruck des Gegenübers (dinge.Ausdruck, 7 Ausdrücke), nur für den Augenblick
  - SICHT["dinge"], SICHT["menschen"]: Gegenstände und Menschen im Bild (dinge.Dinge, YOLOX-S, eigener Faden, ruht beim Sprechen);
    ohne Gesicht schaut Momo auf den Menschen oder den gezeigten Gegenstand
  - Live-Ansicht: Rahmen und Name (momo_blick zeichnet SICHT["rahmen"], SICHT["person"])
"""
import os, sqlite3, threading, time, urllib.request

import kamera_live as kam
import schirm

MODELLE = "/opt/momo/modelle"
YUNET = f"{MODELLE}/face_detection_yunet_2023mar.onnx"
SFACE = f"{MODELLE}/face_recognition_sface_2021dec.onnx"
URLS = {
    YUNET: ["https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx"],
    SFACE: ["https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
            "https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx"],
}
MIN_GROESSE = {YUNET: 100_000, SFACE: 30_000_000}
DB = "/opt/momo/gedaechtnis/momo.db"
BREITE = 640                       # Auswertung auf verkleinertem Bild
BREITE_GESICHT = 960               # Gesichter auf einem größeren Bild suchen (YuNet findet erst ab ~10 px Gesichtsbreite); Ergebnis wird auf BREITE umgerechnet
BLICK_X, BLICK_Y = 2.2, 1.6         # Verstärkung: Weitwinkel-Kamera, Gesichter sind meist nahe der Mitte → Augen bewegten
                                    # sich kaum. MESSEN
SPIEGELN = False                   # MESSEN: Blickrichtung am echten Kopf prüfen; falsche Seite → True
GLEICH = 0.40                      # MESSEN: Kosinus ab hier dieselbe Person (Zoo-Empfehlung 0,363; etwas strenger)
FREMD = 0.30                       # darunter: nicht diese Person
ERKENN_ABSTAND = 0.08              # MESSEN: so weit muss der beste Name vor dem zweitbesten liegen (Kosinus)
ERKENN_TREFFER = 3                 # Merkmale hintereinander, bevor ein Name gilt (vorher 2)
ZWEIFEL_NACH = 3                   # Merkmale hintereinander, die nicht mehr eindeutig passen: Name zurücknehmen
TAKT_ERKENNEN = 0.7                # s zwischen zwei Merkmalen
JE_PERSON = 6                      # Merkmale je Kennenlernen (verschiedene Blickwinkel)
BEWEGUNG = 0.02                    # MESSEN: Anteil geänderter Bildpunkte (160 px breit, Schwelle 25) = Bewegung
RUHIG_TAKT = 0.12                  # s je Auswertung, wenn seit 10 s niemand da ist
# Bewegt Momo selbst den Kopf, ändert sich das ganze Bild: das ist keine Bewegung im Raum,
# und das Gesicht des Gegenübers verschiebt sich, ohne dass er nickt. gespraech.py setzt hier hals.Hals.bewegt ein.
EIGEN_BEWEGUNG = lambda: False
KOPF_NEIGUNG = lambda: 0.0                # Grad, Kamera nach unten = positiv; gespraech.py kann es setzen (boden.py, MESSEN)


def _eigen():
    try: return bool(EIGEN_BEWEGUNG())
    except Exception: return False

SICHT = {"gesicht": None, "rahmen": None, "seit": 0.0, "weg_seit": time.time(), "person": None, "anzahl": 0,
         "ausdruck": None,          # Gesichtsausdruck des Gegenübers („fröhlich“, „traurig“ …), None = neutral/unklar
         "andere": None,            # weitere Gesichter im Bild (leute.andere): {"namen": [...], "fremd": n, "unklar": n, "t": Zeit}
         "leute": [],               # alle Gesichter im Bild mit Namen und Rahmen (leute.liste)
         "dinge": [], "dinge_t": 0.0, "menschen": 0}     # Gegenstände (dinge.py) und Zahl der Menschen (auch ohne Gesicht)
FRONTAL = 0.28                     # Nase höchstens so weit (in Augenabständen) aus der Mitte: Gesicht gilt als „schaut Momo an“; MESSEN
# Sicherheit des Gesichts-Finders.
GESICHT_SCORE = 0.70               # 0,75 → 0,70
MIN_GESICHT = 0.025
NAH_GROESSE = 0.10                 # Gesichtsbreite / Bildbreite, ab der jemand „nah vor ihm“ steht (wie gespraech.VOR_IHM); MESSEN
FREMD_GROESSE = 0.10               # Gesichtsbreite / Bildbreite, ab der „den kenne ich nicht“ entschieden wird (≈ 60 cm); MESSEN
# Aus der Ferne erkennen: Erkannt wurde erst ab 6 % Gesichtsbreite;
# Tom war den ganzen Nachmittag bei 4–5 % im Bild, Momo wusste nicht wer da ist, begrüßte niemanden. Simulation (LFW, 120 Menschen,
# 3 Bekannte, 200 Ziehungen, 1280×720, JPEG 80): ein Merkmal bei 4 % gibt in 91,7 % den richtigen Namen (aus dem 640er-Bild) bzw. 91,5 %
# (Ausschnitt aus dem vollen Bild, Ähnlichkeit zur eigenen Person 0,62 statt 0,56), verwechselt 0 %, Fremder mit Namen ≤ 0,3 % je Merkmal
# (ein Name braucht 3 in Folge). Darum: Erkennen ab ERKENN_MIN, kleine Gesichter (unter VOLL_BIS) aus dem vollen Bild; Dazulernen und
# „fremd“ bleiben nur aus der Nähe (DAZULERNEN_MIN, FREMD_GROESSE). MESSEN am Gerät: Zeilen „erkennt … (Ähnlichkeit …)“ bei 4–6 %.
DUNKEL_GESICHT = 40.0
ERKENN_MIN = 0.04
VOLL_BIS = 0.10
DAZULERNEN_MIN = 0.06
SPRICHT = None                     # threading.Event aus gespraech.py: während Momo spricht, ruht die Gegenstands-Suche (CPU)
BESCHAEFTIGT = None                # Funktion aus gespraech.py: True, solange Momo eine Antwort rechnet oder spricht
AENDERUNG = 0.03                   # ab 3 % geänderter Bildfläche gilt das Bild als verändert (MESSEN)
DINGE_TAKT = 3.0                   # s zwischen zwei Gegenstands-Suchen, wenn jemand da ist (sonst 12 s). Am Jetson gemessen
DINGE_SCHIRM_NEU = 60.0            # s: läuft ein Bildschirm, trotzdem so oft neu suchen (ist er noch da, steht etwas davor?)
AUSDRUCK_TAKT = 1.0                # s zwischen zwei Blicken auf den Gesichtsausdruck
DAZULERNEN = 0.60                  # ab dieser Ähnlichkeit lernt er von einer erkannten Person neue Ansichten dazu
HALTEN = 15.0                      # s: kommt das Gesicht so schnell wieder, bleibt es vorläufig dieselbe Person
SPRUNG_ZEIT = 1.0                  # s: so lange muss das Gesicht an der neuen Stelle bleiben, bevor Momo dorthin wechselt
SPRUNG = 0.18                      # Bildanteil: so weit springt dieselbe Person zwischen zwei Bildern nicht
KONSISTENT = 0.45                  # Kosinus zum neuesten Merkmal: darunter gehört ein Merkmal nicht zur selben Person
_MERKMALE = []                     # letzte Merkmale des aktuellen Gesichts (für kennenlernen)
_BEKANNT = []                      # [(name, vektor)]
_SPERRE = threading.Lock()
GAST = False
DINGE_AN = os.environ.get("MOMO_DINGE", "1") != "0"     # MOMO_DINGE=0 schaltet Gegenstände und Gesichtsausdruck ab


def modell_holen(pfad):
    if os.path.exists(pfad) and os.path.getsize(pfad) > MIN_GROESSE[pfad]:
        return pfad
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    for u in URLS[pfad]:
        try:
            urllib.request.urlretrieve(u, pfad + ".tmp")
            if os.path.getsize(pfad + ".tmp") > MIN_GROESSE[pfad]:
                os.replace(pfad + ".tmp", pfad); return pfad
        except Exception as e:
            print("  Modell-Download fehlgeschlagen:", u, e)
    return None


# ------------------------------------------------------------------ Personen (nur Merkmale, keine Bilder)
def _db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS personen (id INTEGER PRIMARY KEY, name TEXT, merkmal BLOB, zeit TEXT)")
    return c


def _name(n):
    return " ".join(str(n).split()).strip().title()[:40]


def bekannte_laden():
    import numpy as np
    c = _db()
    try:
        z = c.execute("SELECT name, merkmal FROM personen").fetchall()
    finally:
        c.close()
    with _SPERRE:
        _BEKANNT[:] = [(n, np.frombuffer(m, dtype=np.float32)) for n, m in z]
    return namen()


def namen():
    with _SPERRE:
        return sorted({n for n, _ in _BEKANNT})


def kennenlernen(name):
    """Merkmale des Gesichts, das Momo gerade sieht, unter name speichern (nur nach Einwilligung aufrufen)."""
    name = _name(name)
    if GAST: return "Gäste-Modus: Ich merke mir keine Gesichter."
    if not name: return "Kein Name."
    import numpy as np
    with _SPERRE:
        neu = list(_MERKMALE)
    g = SICHT["gesicht"]
    if SICHT.get("anzahl", 0) > 1:
        return "Ich sehe gerade mehrere Gesichter. Die Person soll sich allein vor mich stellen, dann nochmal."
    if not g or time.time() - g["t"] > 2 or len(neu) < 2:
        return "Ich sehe das Gesicht gerade nicht deutlich genug. Die Person soll mich kurz anschauen, dann nochmal."
    jetzt_v = neu[-1]                                                     # wer gerade vor ihm steht (neuestes Merkmal)
    neu = [v for v in neu if float(np.dot(v, jetzt_v)) >= KONSISTENT]     # Merkmale anderer Personen raus
    if len(neu) < 2:
        return "Die Bilder passen nicht zusammen, vielleicht waren es zwei Personen. Bitte allein vor mich stellen, dann nochmal."
    c = _db()
    try:
        with c:
            alt = c.execute("SELECT COUNT(*) FROM personen WHERE name=?", (name,)).fetchone()[0]
            c.executemany("INSERT INTO personen (name, merkmal, zeit) VALUES (?,?,datetime('now','localtime'))",
                          [(name, v.astype("float32").tobytes()) for v in neu])
            # je Person höchstens 3 × JE_PERSON Merkmale, die ältesten fliegen raus
            c.execute("DELETE FROM personen WHERE name=? AND id NOT IN (SELECT id FROM personen WHERE name=? "
                      "ORDER BY id DESC LIMIT ?)", (name, name, 3 * JE_PERSON))
    finally:
        c.close()
    bekannte_laden()
    SICHT["person"] = name
    return f"Gesicht von {name} gespeichert ({len(neu)} Merkmale{', ergänzt' if alt else ''})."


def dazulernen(name, v):
    """Neue Ansicht einer sicher erkannten Person dazunehmen (anderer Winkel, anderes Licht): macht das Wiedererkennen
    stabiler. Nur für Personen, die dem Merken zugestimmt haben (sonst gibt es sie hier nicht), höchstens 3 × JE_PERSON."""
    import numpy as np
    if GAST: return False
    with _SPERRE:
        eigene = [m for n, m in _BEKANNT if n == name]
    if not eigene or len(eigene) >= 3 * JE_PERSON: return False
    if max(float(np.dot(v, m)) for m in eigene) > 0.85: return False      # diese Ansicht kennt er schon
    c = _db()
    try:
        with c:
            c.execute("INSERT INTO personen (name, merkmal, zeit) VALUES (?,?,datetime('now','localtime'))",
                      (name, v.astype("float32").tobytes()))
    finally:
        c.close()
    with _SPERRE: _BEKANNT.append((name, v))
    return True


def umbenennen(alt, neu):
    """Die gespeicherten Merkmale unter dem richtigen Namen führen (der alte war falsch geschrieben). → Zahl der Merkmale."""
    alt, neu = _name(alt), _name(neu)
    if not alt or not neu or alt == neu: return 0
    c = _db()
    try:
        with c:
            n = c.execute("UPDATE personen SET name=? WHERE name=?", (neu, alt)).rowcount
    finally:
        c.close()
    bekannte_laden()
    if SICHT["person"] == alt: SICHT["person"] = neu
    return n


def vergessen(name):
    name = _name(name)
    c = _db()
    try:
        with c:
            n = c.execute("DELETE FROM personen WHERE name=?", (name,)).rowcount
    finally:
        c.close()
    bekannte_laden()
    if SICHT["person"] == name: SICHT["person"] = None
    return f"Gesicht von {name} gelöscht ({n} Merkmale)." if n else f"Ich hatte kein Gesicht von {name} gespeichert."


def _vergleichen(v):
    """Bester Treffer (name, kosinus) über alle gespeicherten Merkmale."""
    import numpy as np
    with _SPERRE:
        if not _BEKANNT: return None, 0.0
        best = {}
        for n, m in _BEKANNT:
            s = float(np.dot(v, m))
            if s > best.get(n, -1.0): best[n] = s
    n = max(best, key=best.get)
    return n, best[n]


def _vergleichen_abstand(v):
    """Bester Treffer mit Abstand zum zweitbesten Menschen: (name, kosinus, kosinus des zweitbesten oder 0)."""
    import numpy as np
    with _SPERRE:
        if not _BEKANNT: return None, 0.0, 0.0
        best = {}
        for n, m in _BEKANNT:
            s_ = float(np.dot(v, m))
            if s_ > best.get(n, -1.0): best[n] = s_
    r = sorted(best.items(), key=lambda x: -x[1])
    return r[0][0], r[0][1], (r[1][1] if len(r) > 1 else 0.0)


def mehrere_menschen(max_alter=30.0):
    """Sieht Momo gerade mehr als einen Menschen? Gesichter allein reichen nicht (im Dämmerlicht findet YuNet nicht jedes),
    darum zählt auch die Menschen-Zahl der Gegenstands-Suche, wenn sie frisch ist."""
    return SICHT.get("anzahl", 0) > 1 or (time.time() - SICHT.get("dinge_t", 0) < max_alter and SICHT.get("menschen", 0) > 1)


def urteil(name, wert, zweit):
    """Was sagt ein Merkmal? → Name (eindeutig dieser Mensch), "fremd" (niemand Bekanntes) oder None (unsicher)."""
    if name and wert >= GLEICH and wert - zweit >= ERKENN_ABSTAND: return name
    if wert < FREMD: return "fremd"
    return None


def gesichter_bericht():
    """Beim Start: Wie gut lassen sich die bekannten Gesichter auseinanderhalten? Zählt Ansichten, die einem anderen Menschen
    ähnlicher sind als den eigenen übrigen (verdächtig: dort wurde vielleicht jemand anderes dazugelernt). → Zeilen fürs Protokoll."""
    import numpy as np
    with _SPERRE: b = list(_BEKANNT)
    namen_ = sorted({n for n, _ in b}); zeilen = []
    for i, a in enumerate(namen_):
        for c in namen_[i + 1:]:
            va, vc = [m for n, m in b if n == a], [m for n, m in b if n == c]
            k = [float(np.dot(x, y)) for x in va for y in vc]
            zeilen.append(f"Gesichter {a} und {c}: einander im Mittel {sum(k) / len(k):.2f} ähnlich, höchstens {max(k):.2f} (Grenze {GLEICH})")
    for a in namen_:
        eig = [m for n, m in b if n == a]
        verd = 0
        for j, x in enumerate(eig):
            selbst = max((float(np.dot(x, y)) for k_, y in enumerate(eig) if k_ != j), default=None)
            fremd_ = max((float(np.dot(x, m)) for n, m in b if n != a), default=None)
            if selbst is not None and fremd_ is not None and fremd_ > selbst: verd += 1
        if verd: zeilen.append(f"Gesicht {a}: {verd} von {len(eig)} Ansichten sind einem anderen Menschen ähnlicher als den eigenen (vielleicht falsch dazugelernt)")
    return zeilen


def vor_dem_schirm(cx, cy, flaechen, dinge_, menschen_klasse=0):
    """Gehört ein Gesicht auf einem erkannten Bildschirm doch zu einem Menschen davor? Ja, wenn ein Menschen-Rahmen (Gegenstands-Suche)
    das Gesicht enthält und deutlich unter den Bildschirm reicht oder höher ist als er: der Körper sitzt im Raum, nicht im Bild."""
    for d in dinge_ or []:
        if d.get("klasse") != menschen_klasse: continue
        if not (abs(cx - d["x"]) <= d["b"] / 2 and abs(cy - d["y"]) <= d["h"] / 2): continue
        for f in flaechen or []:
            if not (abs(cx - f["x"]) <= f["b"] / 2 + SCHIRM_RAND and abs(cy - f["y"]) <= f["h"] / 2 + SCHIRM_RAND): continue
            unten_m, unten_f = d["y"] + d["h"] / 2, f["y"] + f["h"] / 2
            if unten_m - unten_f > 0.25 * f["h"] or d["h"] > 1.2 * f["h"]: return True
    return False


def blick_punkt(jetzt, cx, cy):
    """Wohin die Augen auf dem Display schauen: zum Gesicht, oder solange „blick_ding“ gilt dorthin. Ist der Kopf dort angekommen
    (nach „kopf_da“), geradeaus. Vorher blieben die Augen am Menschen, auch wenn der Kopf woanders hinfuhr."""
    d = SICHT.get("blick_ding")
    if not d or jetzt >= d.get("bis", 0): return cx, cy
    return (0.5, 0.5) if jetzt >= d.get("kopf_da", float("inf")) else (d["x"], d["y"])


# ------------------------------------------------------------------ Schleife
def _ziel(faces, g0, w, h):
    """Welches Gesicht schaut Momo an? Das, das der bisherigen Stelle am nächsten ist (höchstens SPRUNG entfernt),
    sonst das größte. g0 = SICHT["gesicht"] (Mitte x, y als Bildanteil) oder None."""
    zi = max(range(len(faces)), key=lambda i: faces[i][2] * faces[i][3])
    if g0:
        ab = [abs((r[0] + r[2] / 2) / w - g0["x"]) + abs((r[1] + r[3] / 2) / h - g0["y"]) for r in faces]
        if min(ab) <= SPRUNG: zi = min(range(len(ab)), key=ab.__getitem__)
    return zi


# ── Lippenbewegung (Soll N-1): bewegt der Mensch im Bild die Lippen, während ein Satz zu hören ist? ──
# Aus den Merkpunkten von YuNet (Mundwinkel 10–13, Nase 8–9): der Ausschnitt um den Mund wird auf feste Größe gebracht und mit dem
# vorigen Bild verglichen; dieselbe Messung um die Nase zieht ab, was nur Kopfbewegung ist. Gespeichert wird nichts, der Verlauf
# (Zeit, Wert) liegt LIPPEN_S lang im Arbeitsspeicher. Schwelle ungemessen: gespraech.py nutzt die Aussage erst, wenn sie sich an
# Sätzen mit erkannter Stimme bewährt hat (lippen_takt).
LIPPEN_S = 12.0                    # s Verlauf
LIPPEN_BEWEGT = 0.02               # MESSEN: mittlere Änderung im Mund-Ausschnitt (Anteil der Helligkeit) über der an der Nase
LIPPEN_ANTEIL = 0.25               # MESSEN: so viele Bilder des Satzes müssen Bewegung zeigen
LIPPEN_MIN_GROESSE = 0.08          # kleinere Gesichter (Bildanteil): keine Aussage
LIPPEN_MIN_BILDER = 4              # weniger Bilder im Zeitraum: keine Aussage
_LIPPEN = []                       # [(Zeit, Wert)]
_LIPPEN_ALT = {"mund": None, "nase": None, "t": 0.0}


def _ausschnitt(grau, cx, cy, bw, bh):
    import cv2, numpy as np
    h, w = grau.shape[:2]
    x0, x1, y0, y1 = int(max(0, cx - bw / 2)), int(min(w, cx + bw / 2)), int(max(0, cy - bh / 2)), int(min(h, cy + bh / 2))
    if x1 - x0 < 6 or y1 - y0 < 4: return None
    a = cv2.resize(grau[y0:y1, x0:x1], (32, 20), interpolation=cv2.INTER_AREA).astype(np.float32)
    return a - a.mean()                                  # ohne Gesamthelligkeit (Licht ändert sich, Belichtung regelt nach)


def lippen_messen(grau, zeile, jetzt=None):
    """Ein Bild auswerten (grau: Graustufenbild, zeile: Gesicht von YuNet). → Wert oder None; hängt ihn an den Verlauf."""
    import numpy as np
    jetzt = jetzt or time.time()
    mx, my = (float(zeile[10]) + float(zeile[12])) / 2, (float(zeile[11]) + float(zeile[13])) / 2
    breit = abs(float(zeile[12]) - float(zeile[10])) * 1.6
    if breit < 10: _LIPPEN_ALT.update(mund=None, nase=None); return None
    mund = _ausschnitt(grau, mx, my + breit * 0.08, breit, breit * 0.75)
    nase = _ausschnitt(grau, float(zeile[8]), float(zeile[9]) - breit * 0.15, breit, breit * 0.6)
    alt_m, alt_n, alt_t = _LIPPEN_ALT["mund"], _LIPPEN_ALT["nase"], _LIPPEN_ALT["t"]
    _LIPPEN_ALT.update(mund=mund, nase=nase, t=jetzt)
    if mund is None or nase is None or alt_m is None or alt_n is None or jetzt - alt_t > 1.0: return None
    dm, dn = float(np.abs(mund - alt_m).mean()) / 255.0, float(np.abs(nase - alt_n).mean()) / 255.0
    wert = max(0.0, dm - dn)
    with _SPERRE:
        _LIPPEN.append((jetzt, wert, dm, dn))
        while _LIPPEN and jetzt - _LIPPEN[0][0] > LIPPEN_S: _LIPPEN.pop(0)
    return wert


def lippen(von, bis=None):
    """Lippenbewegung im Zeitraum (Uhrzeit time.time()). → {"n": Bilder, "anteil": Anteil mit Bewegung, "mittel": Mittelwert} oder None."""
    bis = bis or time.time()
    with _SPERRE: z = [e for e in _LIPPEN if von <= e[0] <= bis]
    if len(z) < LIPPEN_MIN_BILDER: return None
    ws = [e[1] for e in z]
    # Mund und Nase einzeln
    return {"n": len(ws), "anteil": sum(1 for w in ws if w >= LIPPEN_BEWEGT) / len(ws), "mittel": sum(ws) / len(ws),
            "mund": sum(e[2] for e in z) / len(z) if len(z[0]) > 2 else 0.0, "nase": sum(e[3] for e in z) / len(z) if len(z[0]) > 2 else 0.0}


def lippen_bewegt(von, bis=None):
    """Hat der Mensch im Bild in diesem Zeitraum die Lippen bewegt? True, False oder None (keine Aussage: kein Gesicht, zu klein, zu wenige Bilder)."""
    l = lippen(von, bis)
    return None if l is None else l["anteil"] >= LIPPEN_ANTEIL


# ── Nicken und Kopfschütteln ──
# Aus den Merkpunkten von YuNet: Beim Nicken wandert die Nasenspitze zwischen Augen und Mund auf und ab (Verhältnis „nick“), beim
# Kopfschütteln zwischen den Augen hin und her (Verhältnis „dreh“). Gezählt werden deutliche Richtungswechsel im Verlauf. Gespeichert
# wird nichts; der Verlauf (Zeit, nick, dreh) liegt KOPF_S lang im Arbeitsspeicher. Schwellen ungemessen (MESSEN): gespraech.py
# schreibt bei jedem gesprochenen Ja oder Nein auf eine Frage die Werte dazu ins Protokoll.
KOPF_S = 8.0
NICK_AUSSCHLAG = 0.05              # MESSEN: Hub des Nasen-Verhältnisses je Schwung (Anteil der Strecke Augen–Mund)
DREH_AUSSCHLAG = 0.10              # MESSEN: Hub des Nasen-Versatzes je Schwung (Anteil des Augenabstands)
SCHWUENGE = 3                      # so viele deutliche Richtungswechsel braucht eine Geste (runter-rauf-runter)
_KOPF = []                         # [(Zeit, nick, dreh)]


def kopf_messen(zeile, jetzt=None):
    """Ein Bild auswerten (zeile: Gesicht von YuNet) und an den Verlauf hängen. → (nick, dreh) oder None."""
    jetzt = jetzt or time.time()
    ax, ay = (float(zeile[4]) + float(zeile[6])) / 2, (float(zeile[5]) + float(zeile[7])) / 2          # Mitte der Augen
    mx, my = (float(zeile[10]) + float(zeile[12])) / 2, (float(zeile[11]) + float(zeile[13])) / 2      # Mitte des Mundes
    hoch, breit = my - ay, abs(float(zeile[6]) - float(zeile[4]))
    if hoch < 6 or breit < 6: return None
    nick, dreh = (float(zeile[9]) - ay) / hoch, (float(zeile[8]) - ax) / breit
    with _SPERRE:
        _KOPF.append((jetzt, nick, dreh))
        while _KOPF and jetzt - _KOPF[0][0] > KOPF_S: _KOPF.pop(0)
    return nick, dreh


def _schwuenge(werte, hub):
    """Zahl der deutlichen Richtungswechsel (jeder mindestens hub groß) und der größte Hub."""
    if len(werte) < 3: return 0, 0.0
    n, groesster, ext, richtung = 0, 0.0, werte[0], 0
    for v in werte[1:]:
        if richtung == 0:
            if abs(v - ext) >= hub: richtung = 1 if v > ext else -1; groesster = abs(v - ext); ext = v; n = 1
            continue
        if (v - ext) * richtung > 0: ext = v                 # läuft weiter in dieselbe Richtung: der Umkehrpunkt wandert mit
        elif abs(v - ext) >= hub:                            # deutlich zurück: ein Schwung
            groesster = max(groesster, abs(v - ext)); richtung = -richtung; ext = v; n += 1
    return n, groesster


def kopf_geste(von, bis=None):
    """Hat der Mensch im Zeitraum (Uhrzeit time.time()) genickt oder den Kopf geschüttelt? → ("nicken" | "schuetteln" | None, Werte).
    Beides zugleich oder zu wenige Bilder: keine Aussage. Kopfschütteln gewinnt bei Gleichstand nicht – dann gilt nichts."""
    bis = bis or time.time()
    with _SPERRE: ws = [(n, d) for t, n, d in _KOPF if von <= t <= bis]
    werte = {"bilder": len(ws), "nick": 0, "nick_hub": 0.0, "dreh": 0, "dreh_hub": 0.0}
    if len(ws) < 6: return None, werte
    werte["nick"], werte["nick_hub"] = _schwuenge([n for n, _ in ws], NICK_AUSSCHLAG)
    werte["dreh"], werte["dreh_hub"] = _schwuenge([d for _, d in ws], DREH_AUSSCHLAG)
    nickt, dreht = werte["nick"] >= SCHWUENGE, werte["dreh"] >= SCHWUENGE
    return ("nicken" if nickt and not dreht else "schuetteln" if dreht and not nickt else None), werte


def schleife(gesicht_senden, ereignis=lambda *a: None, erkannt=None, neu_cb=None, bewegung_cb=None, weitere=None):
    import cv2, numpy as np
    import leute
    alle = leute.Leute()
    cv2.setNumThreads(2)           # 2 von 6 Kernen: Whisper, llama.cpp und Stimme behalten Luft (flüssiger Ablauf)
    m = modell_holen(YUNET)
    if not m:
        ereignis("info", "Sehen aus: YuNet-Modell fehlt"); return
    s = None if GAST else modell_holen(SFACE)
    rec = cv2.FaceRecognizerSF.create(s, "") if s else None
    if not GAST and not rec: ereignis("info", "Wiedererkennen aus: SFace-Modell fehlt")
    if rec:
        print(f"  Sehen: kenne {len(bekannte_laden())} Menschen: {', '.join(namen()) or '(noch niemanden)'}")
        try:
            for z_ in gesichter_bericht(): print("  Sehen: " + z_)
        except Exception as e_: print("  Sehen: Bericht der Gesichter:", repr(e_)[:80])
    leser = None
    if DINGE_AN:
        try:
            import dinge
            fp = dinge.modell_holen(dinge.FER)
            leser = dinge.Ausdruck(fp) if fp else None
            print("  Sehen: Gesichtsausdruck erkennen " + ("an (7 Ausdrücke)" if leser else "aus (Modell fehlt)"), flush=True)
        except Exception as e:
            print("  Sehen: Gesichtsausdruck aus:", repr(e))
    ausdruck_t, stimmen_a = 0.0, []
    sprung_seit = 0.0
    det = None
    letzte_nr, letzter_blick, letztes_merkmal = -1, 0.0, 0.0
    kandidat, treffer, fremd, gemeldet, zweifel = None, 0, 0, False, 0
    zuletzt_wer, gehalten, gelernt_t = None, False, 0.0
    vorher, bew_n, bew_t, takt_t = None, 0, 0.0, 0.0
    kein_bild_t = time.time() - 20
    while True:
        if not SICHT["gesicht"] and time.time() - SICHT["weg_seit"] > 10:
            warte = RUHIG_TAKT - (time.monotonic() - takt_t)
            if warte > 0: time.sleep(warte)
        takt_t = time.monotonic()
        with kam.NEU:
            kam.NEU.wait_for(lambda: kam.LETZTES["nr"] != letzte_nr, timeout=2)
            jpg, letzte_nr, bild_t = kam.LETZTES["bild"], kam.LETZTES["nr"], kam.LETZTES.get("t")
        if not jpg:
            if time.time() - kein_bild_t > 30:           # im Protokoll sichtbar machen, wenn die Kamera nichts liefert
                kein_bild_t = time.time(); print("  Sehen: die Kamera liefert kein Bild", flush=True)
            continue
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        h0, w0 = img.shape[:2]
        f = BREITE / w0
        klein = cv2.resize(img, (BREITE, int(h0 * f)))
        h, w = klein.shape[:2]
        # Gesichter auf einem größeren Bild suchen, damit auch weiter entfernte Menschen gefunden werden. Koordinaten danach auf klein (BREITE) umrechnen.
        gw = min(BREITE_GESICHT, w0); gk = gw / BREITE
        gross = klein if gw <= BREITE else cv2.resize(img, (gw, int(round(h * gk))))
        gh_, gw_ = gross.shape[:2]
        if det is None or det.getInputSize() != (gw_, gh_):
            det = cv2.FaceDetectorYN.create(m, "", (gw_, gh_), score_threshold=0.6)
        _, faces = det.detect(gross)
        if faces is not None and len(faces) and gross is not klein:
            faces = faces.copy(); faces[:, :14] /= (gw_ / w)
        if faces is not None and len(faces): faces = faces[(faces[:, 2] / klein.shape[1] >= MIN_GESICHT) & (faces[:, -1] >= GESICHT_SCORE)]
        jetzt = time.time()
        if faces is not None and len(faces) and not SCHIRM_GESICHTER:        # Gesichter im Fernseher sind keine Besucher
            fl = schirme()
            if fl:
                drin = np.array([auf_schirm((float(z[0]) + float(z[2]) / 2) / w, (float(z[1]) + float(z[3]) / 2) / h, fl) for z in faces])
                if drin.any():                                     # Menschen vor dem Bildschirm und erkannte Bekannte sind keine Fernseh-Gesichter
                    dg_ = SICHT.get("dinge") if time.time() - SICHT.get("dinge_t", 0) < 30 else []
                    g0_, p0_ = SICHT.get("gesicht"), SICHT.get("person")
                    for i_ in np.nonzero(drin)[0]:
                        z = faces[i_]; fx_, fy_ = (float(z[0]) + float(z[2]) / 2) / w, (float(z[1]) + float(z[3]) / 2) / h
                        bekannt_ = bool(p0_ not in (None, "?") and g0_ and abs(fx_ - g0_["x"]) + abs(fy_ - g0_["y"]) <= SPRUNG / 2)
                        if not schirm_gesicht(fx_, fy_, fl, dg_, bekannt_, jetzt, dinge.MENSCH): drin[i_] = False   # läuft nicht, Bekannter, Mensch davor
                if drin.any():
                    # Momo nimmt sie wahr („im Fernseher sind Menschen“, Rahmen in der Live-Ansicht, steht in seiner Lage),
                    # behandelt sie aber nicht als Besucher: sie können ihm nicht antworten.
                    if jetzt - SICHT.get("schirm_gesicht_t", 0) > 300:
                        print(f"  Sehen: {int(drin.sum())} Gesicht(er) im Fernseher/Bildschirm (wahrgenommen, keine Besucher)", flush=True)
                        ereignis("sieht", "Menschen im Fernseher: wahrgenommen, keine Besucher")
                    SICHT["schirm_gesicht_t"], SICHT["schirm_n"] = jetzt, int(drin.sum())
                    SICHT["schirm_rahmen"] = [[float(z[0]) / w, float(z[1]) / h, float(z[2]) / w, float(z[3]) / h] for z in faces[drin]][:4]
                    faces = faces[~drin]
                elif jetzt - SICHT.get("schirm_gesicht_t", 0) > 3: SICHT["schirm_rahmen"], SICHT["schirm_n"] = [], 0
            elif SICHT.get("schirm_rahmen"): SICHT["schirm_rahmen"], SICHT["schirm_n"] = [], 0
        elif SICHT.get("schirm_rahmen") and jetzt - SICHT.get("schirm_gesicht_t", 0) > 3: SICHT["schirm_rahmen"], SICHT["schirm_n"] = [], 0
        grau = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(klein, (160, int(160 * h / w))), cv2.COLOR_BGR2GRAY), (5, 5), 0)
        SICHT["grau"] = grau                              # kleines Graubild: daran erkennen die Sucher, ob sich etwas geändert hat
        SICHT["hell"] = float(grau.mean())                # mittlere Helligkeit 0–255: plötzlich fast schwarz = Kamera verdeckt (gespraech.dunkel_takt)
        if hasattr(kam, "belichtung_takt"):               # Verstärkung der Kamera nachführen; zählt das Gesicht, wenn eines da ist
            rg_ = SICHT.get("rahmen")
            gs_ = grau[int(rg_[1] * grau.shape[0]):int((rg_[1] + rg_[3]) * grau.shape[0]) + 1, int(rg_[0] * grau.shape[1]):int((rg_[0] + rg_[2]) * grau.shape[1]) + 1] if rg_ else None
            kam.belichtung_takt(float(gs_.mean()) if gs_ is not None and gs_.size else None, bild=SICHT["hell"])
        if vorher is not None and vorher.shape == grau.shape and (faces is None or not len(faces)) and not _eigen():
            maske = cv2.absdiff(grau, vorher) > 25
            if maske.mean() > BEWEGUNG:
                bew_n += 1
                if bew_n >= 2 and jetzt - bew_t > 2.0:            # zwei Bilder hintereinander: keine Störung
                    bew_t = jetzt
                    ys, xs = np.nonzero(maske)
                    bx, by = float(xs.mean() / maske.shape[1]), float(ys.mean() / maske.shape[0])
                    gx = (2 * bx - 1) if SPIEGELN else (1 - 2 * bx)
                    gesicht_senden({"t": "gaze", "x": round(gx, 2), "y": round(1 - 2 * by, 2)})
                    ereignis("sieht", f"Bewegung ({maske.mean():.0%} des Bildes)")
                    if bewegung_cb: threading.Thread(target=bewegung_cb, args=(bx, by), daemon=True).start()
            else:
                bew_n = 0
        vorher = grau
        if faces is not None and len(faces):
            # Bei der Person bleiben, die er schon anschaut (das Gesicht, das der letzten Stelle am nächsten ist). Vorher nahm er
            # immer das größte: bei zwei etwa gleich großen Gesichtern sprang er hin und her, verwarf jedes Mal die Merkmale
            # und erkannte niemanden.
            zi = _ziel(faces, SICHT["gesicht"], w, h)
            zeile = faces[zi]
            x, y, bw, bh = (float(v) for v in zeile[:4])
            cx, cy = (x + bw / 2) / w, (y + bh / 2) / h
            SICHT["anzahl"] = len(faces)
            neu = SICHT["gesicht"] is None
            # Springt das größte Gesicht zu einer anderen Stelle, ist es eine andere Person: Merkmale nicht mischen.
            sprung = bool(not neu and abs(cx - SICHT["gesicht"]["x"]) + abs(cy - SICHT["gesicht"]["y"]) > SPRUNG)
            # Zwei Gesichter, von denen je Bild nur eines gefunden wird: nicht bei jedem Bild wechseln. Erst wenn das andere
            # Gesicht SPRUNG_ZEIT lang allein da ist, schaut Momo dorthin.
            alle.takt([(float(z[0]) / w, float(z[1]) / h, float(z[2]) / w, float(z[3]) / h) for z in faces], jetzt,
                      haupt=None if sprung else zi, haupt_name=None if neu else SICHT["person"])
            nb_ = alle.faellig(jetzt, ERKENN_MIN) if rec else None
            if nb_:                                                # wer steht noch im Bild?
                zn_ = next(z for z in faces if abs((float(z[0]) + float(z[2]) / 2) / w - nb_["x"]) + abs((float(z[1]) + float(z[3]) / 2) / h - nb_["y"]) < 1e-6).copy()
                voll_ = nb_["groesse"] < VOLL_BIS and f < 1.0
                if voll_: zn_[:14] = zn_[:14] / f
                va = rec.feature(rec.alignCrop(img if voll_ else klein, zn_)).ravel().astype(np.float32)
                va /= (np.linalg.norm(va) + 1e-9)
                wer_ = alle.merkmal(nb_, urteil(*_vergleichen_abstand(va)), jetzt)
                if wer_:
                    ereignis("sieht", f"erkennt außerdem {wer_}")
                    print(f"  Sehen: erkennt außerdem {wer_} ({len(faces)} Gesichter im Bild)", flush=True)
                    if weitere: threading.Thread(target=weitere, args=(wer_,), daemon=True).start()
            SICHT["leute"], SICHT["andere"] = alle.liste(), alle.andere(jetzt)
            if sprung:
                if not sprung_seit: sprung_seit = jetzt
                if jetzt - sprung_seit < SPRUNG_ZEIT: continue
                neu = True
            sprung_seit = 0.0
            # Von vorn? Die Nase liegt dann mittig zwischen den Augen (Merkpunkte von YuNet: Augen 4–7, Nase 8–9).
            augen = abs(float(zeile[6]) - float(zeile[4]))
            if augen > 2 and abs(float(zeile[8]) - (float(zeile[4]) + float(zeile[6])) / 2) < FRONTAL * augen:
                SICHT["frontal_t"] = time.time()
            SICHT["gesicht"] = {"x": cx, "y": cy, "groesse": bw / w, "t": jetzt, "t_bild": bild_t}      # t_bild: Bild kam von der Kamera (hals.py: Verzug)
            if bw / w >= NAH_GROESSE: SICHT["nah_t"] = jetzt      # zuletzt stand jemand nah vor ihm (für war_nah)
            SICHT["rahmen"] = [x / w, y / h, bw / w, bh / h]
            if neu or bw / w < LIPPEN_MIN_GROESSE: _LIPPEN_ALT.update(mund=None, nase=None)      # anderes Gesicht oder zu klein: kein Vergleich mit dem vorigen Bild
            if neu:
                with _SPERRE: _KOPF.clear()                    # anderes Gesicht: Kopfbewegung beginnt neu
            if bw / w >= LIPPEN_MIN_GROESSE:                 # Lippenbewegung des Gegenübers (für „wer spricht“)
                try: lippen_messen(cv2.cvtColor(klein, cv2.COLOR_BGR2GRAY), zeile, jetzt)
                except Exception: pass
                if _eigen():                                 # Momo dreht selbst den Kopf: kein Nicken/Schütteln daraus lesen
                    with _SPERRE: _KOPF.clear()
                else:
                    try: kopf_messen(zeile, jetzt)           # Nicken und Kopfschütteln (Antwort auf Momos Fragen)
                    except Exception: pass
            if neu:
                # Kopf gedreht, kurz verdeckt: Gesicht kommt nach wenigen Sekunden wieder → vorläufig dieselbe Person. Drei klar fremde Merkmale kippen es.
                gehalten = bool(zuletzt_wer and jetzt - SICHT.get("weg_seit", 0) < HALTEN and not sprung)
                SICHT["seit"], SICHT["person"] = jetzt, (zuletzt_wer if gehalten else None)
                kandidat, treffer, fremd, gemeldet, zweifel = (zuletzt_wer if gehalten else None), 0, 0, gehalten, 0
                with _SPERRE: _MERKMALE.clear()
                stimmen_a, SICHT["ausdruck"] = [], None
                ereignis("sieht", f"Gesicht erkannt (Größe {bw / w:.0%} der Bildbreite)")
                print(f"  Sehen: Gesicht im Bild (Breite {bw / w:.0%} des Bildes, {len(faces)} Gesicht(er), Sicherheit {float(zeile[-1]):.2f}, Bild-Helligkeit {SICHT.get('hell') or 0:.0f})", flush=True)
                if neu_cb: threading.Thread(target=neu_cb, daemon=True).start()
            if jetzt - letzter_blick > 0.2:
                ax_, ay_ = blick_punkt(jetzt, cx, cy)
                gx = (2 * ax_ - 1) if SPIEGELN else (1 - 2 * ax_)    # Bild links = Momos linke Seite = auf dem Display rechts
                gy = 1 - 2 * ay_
                gx, gy = max(-1.0, min(1.0, gx * BLICK_X)), max(-1.0, min(1.0, gy * BLICK_Y))
                gesicht_senden({"t": "gaze", "x": round(gx, 2), "y": round(gy, 2)})
                letzter_blick = jetzt
            if leser and jetzt - ausdruck_t > AUSDRUCK_TAKT and bw / w > 0.05:
                ausdruck_t = jetzt
                wort, _p = leser.lies(klein, zeile)
                stimmen_a = (stimmen_a + [wort])[-5:]
                # Ein Gefühl gilt erst nach 4 von 5 Blicken, „neutral“ nach 3
                if stimmen_a.count(wort) >= (3 if wort == "neutral" else 4):
                    neu_a = None if wort == "neutral" else wort
                    if neu_a != SICHT["ausdruck"]:
                        SICHT["ausdruck"] = neu_a
                        ereignis("sieht", f"Gesichtsausdruck: {wort}")
                        print(f"  Sehen: Gesichtsausdruck {wort}", flush=True)
            if rec and jetzt - letztes_merkmal > TAKT_ERKENNEN and bw / w >= ERKENN_MIN:
                letztes_merkmal = jetzt
                if bw / w < VOLL_BIS and f < 1.0:                    # kleines Gesicht: Ausschnitt aus dem vollen Kamerabild
                    zg_ = zeile.copy(); zg_[:14] = zg_[:14] / f
                    v = rec.feature(rec.alignCrop(img, zg_)).ravel().astype(np.float32)
                else:
                    v = rec.feature(rec.alignCrop(klein, zeile)).ravel().astype(np.float32)
                v /= (np.linalg.norm(v) + 1e-9)
                with _SPERRE:
                    _MERKMALE.append(v); del _MERKMALE[:-JE_PERSON]
                n, sim, zweit = _vergleichen_abstand(v)
                u = urteil(n, sim, zweit)
                if u not in (None, "fremd"):
                    treffer = treffer + 1 if u == kandidat else 1
                    kandidat, fremd = u, 0
                    zweifel = zweifel + 1 if SICHT["person"] not in (None, "?", u) else 0
                    if treffer >= ERKENN_TREFFER:
                        if SICHT["person"] != n:
                            ereignis("sieht", f"erkennt {n} (Ähnlichkeit {sim:.2f})")
                            print(f"  Sehen: erkennt {n} (Ähnlichkeit {sim:.2f}, Abstand zum nächsten {sim - zweit:.2f})", flush=True)
                        SICHT["person"], zuletzt_wer, gehalten, zweifel = n, n, False, 0
                        SICHT["bekannt_t"], SICHT["bekannt_wer"] = time.time(), n
                    # Nur allein im Bild
                    if sim >= DAZULERNEN and bw / w >= DAZULERNEN_MIN and SICHT["person"] == n and not gehalten and jetzt - gelernt_t > 20 and len(faces) == 1 and not mehrere_menschen():
                        gelernt_t = jetzt
                        if dazulernen(n, v): ereignis("sieht", f"lernt eine neue Ansicht von {n} dazu")
                else:
                    treffer = 0
                    if SICHT["person"] not in (None, "?"): zweifel += 1
                if zweifel >= ZWEIFEL_NACH and SICHT["person"] not in (None, "?"):
                    # Das Gesicht passt nicht mehr eindeutig zum Namen (anderer Mensch, Blick ist zum Nachbarn gerückt): unbekannt,
                    # bis es sich wieder klar zuordnen lässt oder der Mensch sich vorstellt. Merkmale nicht mit dem vorigen mischen.
                    print(f"  Sehen: Name {SICHT['person']} zurückgenommen (Gesicht passt nicht mehr eindeutig: beste Ähnlichkeit {sim:.2f} zu {n}, Abstand {sim - zweit:.2f})", flush=True)
                    ereignis("sieht", f"nicht mehr sicher, ob es {SICHT['person']} ist")
                    SICHT["person"], zuletzt_wer, gehalten, kandidat, treffer, zweifel, gemeldet = None, None, False, None, 0, 0, False
                    with _SPERRE: _MERKMALE.clear()
                if u == "fremd" and bw / w >= FREMD_GROESSE:          # im Dunkeln nicht „fremd“
                    try:
                        hell_ = float(cv2.cvtColor(klein[max(0, int(y)):int(y + bh), max(0, int(x)):int(x + bw)], cv2.COLOR_BGR2GRAY).mean())
                    except Exception: hell_ = 255.0
                    if hell_ < DUNKEL_GESICHT:
                        if time.time() - SICHT.get("dunkel_gesicht_t", 0) > 60:
                            print(f"  Sehen: Gesicht zu dunkel zum Erkennen (Helligkeit {hell_:.0f}, Grenze {DUNKEL_GESICHT:.0f}): keine Entscheidung „fremd“", flush=True)
                        SICHT["dunkel_gesicht_t"], SICHT["dunkel_hell"] = time.time(), hell_
                        u = None
                if u == "fremd" and bw / w >= FREMD_GROESSE:
                    # „Fremd“ nur aus der Nähe entscheiden: ein kleines Gesicht (weit weg, schräg) gibt auch bei Bekannten
                    # niedrige Ähnlichkeit.
                    fremd += 1; treffer = 0
                    if fremd >= 3 and (SICHT["person"] is None or gehalten):
                        war_gehalten = gehalten
                        SICHT["person"], gehalten, zuletzt_wer = "?", False, None
                        if war_gehalten: gemeldet = False                 # doch jemand anderes: neu melden
                        ereignis("sieht", f"unbekanntes Gesicht (beste Ähnlichkeit {sim:.2f})")
                if not gemeldet and SICHT["person"] is not None:
                    gemeldet = True
                    if erkannt:
                        p = SICHT["person"]
                        threading.Thread(target=erkannt, args=(None if p == "?" else p,), daemon=True).start()
        else:
            if SICHT["gesicht"] and jetzt - SICHT["gesicht"]["t"] > 1.5:
                SICHT["gesicht"], SICHT["rahmen"], SICHT["person"], SICHT["weg_seit"] = None, None, None, jetzt
                SICHT["anzahl"], SICHT["ausdruck"], SICHT["andere"], SICHT["leute"] = 0, None, None, []
                ereignis("sieht", "kein Gesicht mehr im Bild")
                print("  Sehen: kein Gesicht mehr im Bild", flush=True)


DINGE_WEG_NACH = 3                  # so viele Suchen hintereinander muss ein Gegenstand fehlen, bevor er als verschwunden gemeldet wird


def dinge_melden(zustand, namen, weg_nach=DINGE_WEG_NACH):
    """Soll die Gegenstands-Zeile neu ins Protokoll? Nur wenn etwas dazukommt oder wirklich verschwindet."""
    vorher = set(zustand)
    for n in namen: zustand[n] = 0
    for n in [n for n in zustand if n not in namen]:
        zustand[n] += 1
        if zustand[n] >= weg_nach: del zustand[n]
    return set(zustand) != vorher, sorted(n for n, k in zustand.items() if k)


def geaendert(alt, schwelle=None, ohne=None):
    """Hat sich das Bild gegenüber dem Graubild alt sichtbar geändert? → (ja/nein, aktuelles Graubild).
    Maß: Anteil der Bildpunkte, die sich um mehr als 25 Graustufen unterscheiden (wie bei „Bewegung“).
    ohne: Bildschirm-Flächen (Mitte x/y, Breite b, Höhe h als Bildanteil), die nicht mitzählen: was im Fernseher passiert,
    ist keine Änderung im Raum. Bleibt neben den Bildschirmen weniger als ein Zehntel des Bildes, zählt wieder alles."""
    import numpy as np
    neu = SICHT.get("grau")
    if neu is None: return False, alt
    if alt is None or alt.shape != neu.shape: return True, neu
    diff = np.abs(neu.astype(np.int16) - alt.astype(np.int16)) > 25
    if ohne:
        h, w = diff.shape
        zaehlt = np.ones((h, w), bool)
        for f in ohne:
            x0, x1 = int(max(0, (f["x"] - f["b"] / 2 - SCHIRM_RAND) * w)), int(min(w, (f["x"] + f["b"] / 2 + SCHIRM_RAND) * w + 1))
            y0, y1 = int(max(0, (f["y"] - f["h"] / 2 - SCHIRM_RAND) * h)), int(min(h, (f["y"] + f["h"] / 2 + SCHIRM_RAND) * h + 1))
            zaehlt[y0:y1, x0:x1] = False
        if zaehlt.mean() >= 0.1: diff = diff[zaehlt]
    return float(diff.mean()) >= (AENDERUNG if schwelle is None else schwelle), neu


def _dinge_faden(gesicht_senden, ereignis):
    """Eigener Faden: Gegenstände im Bild suchen (YOLOX-S braucht einige Zehntelsekunden und darf den Blick nicht bremsen).
    Ohne Gesicht schaut Momo auf den Menschen (auch von hinten/seitlich) oder auf den Gegenstand, den man ihm zeigt."""
    import cv2, numpy as np, dinge
    pfad = dinge.modell_holen(dinge.YOLOX)
    if not pfad:
        ereignis("info", "Gegenstände erkennen aus: YOLOX-Modell fehlt"); print("  Sehen: Gegenstände aus (Modell fehlt)"); return
    finder = dinge.Dinge(pfad)
    print("  Sehen: Gegenstände erkennen an (YOLOX-S, 80 Klassen)", flush=True)
    nr, gemeldet, bild_alt, gesucht, gesucht_t, gespart = -1, "", None, 0, 0.0, 0
    lauf_alt = None                                                    # voriges Graubild für schirm_lief (jeder Takt)
    stabil = {}                                                        # dinge_melden
    while True:
        time.sleep(DINGE_TAKT)
        if (SPRICHT is not None and SPRICHT.is_set()) or (BESCHAEFTIGT is not None and BESCHAEFTIGT()): continue
        # Nur suchen, wenn sich das Bild seit der letzten Suche verändert hat. Steht alles still, bleibt das letzte Ergebnis gültig.
        # Ein laufender Fernseher ändert das Bild ständig.
        fl = schirme()
        anders, bild_neu = geaendert(bild_alt, ohne=fl)
        if fl and schirm_lief(lauf_alt, bild_neu, fl): SICHT["schirm_lief_t"] = time.time()   # Szene nur im Bildschirm: er läuft
        lauf_alt = bild_neu
        if SCHIRM_PRUEFER.neu: SCHIRM_PRUEFER.neu, anders = False, True      # eben nachgesehen: gleich neu bewerten
        if not anders and fl:
            if time.monotonic() - gesucht_t > DINGE_SCHIRM_NEU: anders = True
            else:
                gespart += 1
                if gespart in (1, 200, 2000): print(f"  Sehen: Bild ändert sich nur auf dem Bildschirm: Gegenstands-Suche ausgelassen ({gespart}×)", flush=True)
        if not anders:
            if SICHT.get("dinge_t"): SICHT["dinge_t"] = time.time()      # Ergebnis gilt weiter
            if SICHT.get("schirme"): SICHT["schirm_t"] = time.time()
            continue
        bild_alt = bild_neu; gesucht += 1; gesucht_t = time.monotonic()
        jpg, n = kam.LETZTES["bild"], kam.LETZTES["nr"]
        if not jpg or n == nr: continue
        nr = n
        try:
            img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            if img is None: continue
            h0, w0 = img.shape[:2]
            t = time.monotonic()
            r = finder.finde(cv2.resize(img, (BREITE, int(h0 * BREITE / w0))))
            SICHT["dinge"], SICHT["dinge_t"], SICHT["dinge_ms"] = r, time.time(), int((time.monotonic() - t) * 1000)
            SICHT["dinge_nr"] = SICHT.get("dinge_nr", 0) + 1          # Nummer der Suche (für „in mehreren Suchen gesehen“)
            SICHT["menschen"] = sum(1 for d in r if d["klasse"] == dinge.MENSCH)
            if any(d["name"] == "ein Handy" for d in r): SICHT["handy_t"] = time.time()      # für „telefoniert gerade“
            fl = [d for d in r if d["name"] in SCHIRM_NAMEN]
            if fl:
                alle_ = len(fl)
                fl = SCHIRM_PRUEFER.echte(fl, lambda d: schirm_ausschnitt(img, d), SCHIRM_FRAGE)      # ein Fenster ist kein Fernseher
                if fl: SICHT["schirme"], SICHT["schirm_t"] = fl, time.time()
                elif alle_ and SICHT.get("schirme"):           # nur Fenster: auch das, was davor als Film galt, ist hinfällig
                    SICHT.update(schirme=[], schirm_t=0, schirm_lief_t=0, schirm_gesicht_t=0, schirm_rahmen=[], schirm_n=0)
            text = dinge.satz(r)
            neu_, eben_ = dinge_melden(stabil, [d["name"] for d in r if d["klasse"] != dinge.MENSCH])
            if neu_:
                if eben_: text = (text + ", " if text else "") + "eben noch: " + ", ".join(dinge.nenne(n) for n in eben_)
                gemeldet = text
                ereignis("sieht", f"Gegenstände: {text or 'keine'}")
                print(f"  Sehen: Gegenstände: {text or 'keine'}  ({SICHT['dinge_ms']} ms)", flush=True)
            # Boden, Hindernisse, Ziele: nur sehen, bewegt nichts
            try:
                import boden
                SICHT["boden"] = dict(boden.auswerten(img, KOPF_NEIGUNG(), [d for d in r if d["name"] not in dinge.HINTERGRUND]), t=time.time())
            except Exception as e_:
                if not SICHT.get("boden_fehler"): print("  Sehen: Boden:", repr(e_)[:100], flush=True)
                SICHT["boden_fehler"] = True
            # Gegenstände mit Lage im Bild (0…1), für den Blick auf etwas Gezeigtes
            SICHT["dinge_boxen"] = {"t": time.time(), "liste": [{"name": d["name"], "x": d["x"], "y": d["y"], "h": d.get("h", 0.0)}
                                                                for d in r if d["klasse"] != dinge.MENSCH and d["name"] not in dinge.HINTERGRUND]}
            if not SICHT["gesicht"]:                               # kein Gesicht: Mensch (Kopfhöhe), Tier (Kopfhöhe) oder gezeigter Gegenstand
                ziel = next((d for d in r if d["klasse"] == dinge.MENSCH), None) or next((d for d in r if d["name"] in TIERE), None)
                zx, zy = (ziel["x"], ziel["y"] - 0.3 * ziel["h"]) if ziel else (None, None)
                if not ziel:
                    ziel = next((d for d in r if d["name"] not in dinge.HINTERGRUND), None)
                    if ziel: zx, zy = ziel["x"], ziel["y"]
                # Für den Kopf: wohin schauen ohne Gesicht
                SICHT["ziel_ohne_gesicht"] = {"x": zx, "y": zy, "t": time.time(), "was": ziel["name"]} if ziel and ziel["name"] != "ein Handy" else None
                if ziel:
                    gx = (2 * zx - 1) if SPIEGELN else (1 - 2 * zx)
                    gesicht_senden({"t": "gaze", "x": round(max(-1.0, min(1.0, gx * BLICK_X)), 2),
                                    "y": round(max(-1.0, min(1.0, (1 - 2 * zy) * BLICK_Y)), 2)})
        except Exception as e:
            print("  Sehen: Gegenstände, Fehler:", repr(e)); time.sleep(5)


# Gesichter auf einem Bildschirm sind keine Menschen im Raum.
SCHIRM_NAMEN = ("ein Bildschirm", "ein Laptop")
SCHIRM_PRUEFER, SCHIRM_FRAGE = schirm.Pruefer(), None      # SCHIRM_FRAGE(data-url) → Wort, gesetzt von gespraech.py


def schirm_ausschnitt(img, d, rand=0.2):
    """Ausschnitt um einen gemeldeten Bildschirm → (Graubild 32×32 des Rahmens, data-url mit etwas Umgebung)."""
    import base64, cv2
    h, w = img.shape[:2]
    def teil(r):
        x0, x1 = int(max(0, (d["x"] - d["b"] * (.5 + r)) * w)), int(min(w, (d["x"] + d["b"] * (.5 + r)) * w))
        y0, y1 = int(max(0, (d["y"] - d["h"] * (.5 + r)) * h)), int(min(h, (d["y"] + d["h"] * (.5 + r)) * h))
        return img[y0:max(y1, y0 + 2), x0:max(x1, x0 + 2)]
    gross = teil(rand); f = min(1.0, 640 / max(gross.shape[:2]))
    ok, j = cv2.imencode(".jpg", cv2.resize(gross, None, fx=f, fy=f) if f < 1 else gross, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return cv2.resize(cv2.cvtColor(teil(0), cv2.COLOR_BGR2GRAY), (32, 32)), "data:image/jpeg;base64," + base64.b64encode(j.tobytes()).decode() if ok else None


TIERE = {"ein Vogel", "eine Katze", "ein Hund", "ein Pferd", "ein Schaf", "eine Kuh", "ein Elefant", "ein Bär", "ein Zebra", "eine Giraffe"}
SCHIRM_HALTEN = 120.0              # s: so lange gilt ein Bildschirm weiter, wenn eine Suche ihn einmal nicht findet (MESSEN)
SCHIRM_RAND = 0.04                 # Zugabe um den Rahmen (Bildanteil), der Gehäuserand gehört dazu
SCHIRM_GESICHTER = os.environ.get("MOMO_SCHIRM_GESICHTER", "0") == "1"
# Ein Gesicht auf einem erkannten Bildschirm zählt nur dann als Fernseh-Gesicht, wenn der Bildschirm läuft: Bis eben änderte
# sich das Bild nur innerhalb seines Rahmens (SICHT["schirm_lief_t"], gesetzt von der Gegenstands-Suche), oder es waren
# eben noch Fernseh-Gesichter darauf, nachdem er gelaufen war.
SCHIRM_LAEUFT_S = 90.0             # s: so lange gilt ein Bildschirm nach der letzten Änderung nur in seinem Rahmen als laufend (MESSEN)
SCHIRM_FOLGE_S = 1800.0            # s: Fernseh-Gesichter halten ihn als laufend, solange er in dieser Zeit einmal gelaufen ist


def schirm_lief(alt, neu, flaechen, schwelle=None):
    """Ändert sich zwischen zwei kleinen Graubildern etwas nur innerhalb der Bildschirm-Rahmen? (Szene im Fernseher wechselt.)
    Ändert sich auch daneben etwas (jemand geht vorbei, Licht geht an), zählt es nicht: dann ist nicht zu sagen, woher es kommt."""
    import numpy as np
    if alt is None or neu is None or alt.shape != neu.shape or not flaechen: return False
    s_ = AENDERUNG if schwelle is None else schwelle
    diff = np.abs(neu.astype(np.int16) - alt.astype(np.int16)) > 25
    h, w = diff.shape
    innen = np.zeros((h, w), bool)
    for f in flaechen:
        x0, x1 = int(max(0, (f["x"] - f["b"] / 2) * w)), int(min(w, (f["x"] + f["b"] / 2) * w + 1))
        y0, y1 = int(max(0, (f["y"] - f["h"] / 2) * h)), int(min(h, (f["y"] + f["h"] / 2) * h + 1))
        innen[y0:y1, x0:x1] = True
    rand = np.zeros((h, w), bool)                                  # Gehäuserand (SCHIRM_RAND) zählt weder innen noch außen
    for f in flaechen:
        x0, x1 = int(max(0, (f["x"] - f["b"] / 2 - SCHIRM_RAND) * w)), int(min(w, (f["x"] + f["b"] / 2 + SCHIRM_RAND) * w + 1))
        y0, y1 = int(max(0, (f["y"] - f["h"] / 2 - SCHIRM_RAND) * h)), int(min(h, (f["y"] + f["h"] / 2 + SCHIRM_RAND) * h + 1))
        rand[y0:y1, x0:x1] = True
    aussen = ~rand
    if not innen.any() or aussen.mean() < 0.1: return False
    return bool(diff[innen].mean() >= s_ and diff[aussen].mean() < s_)


def schirm_gesicht(fx, fy, flaechen, dinge_, bekannt, jetzt=None, menschen_klasse=0):
    """Ist dieses Gesicht (Mitte fx/fy als Bildanteil) ein Gesicht im Fernseher? Ja, wenn es auf einem Bildschirm liegt, der läuft,
    und weder ein erkannter Bekannter noch ein Mensch davor ist (Menschen-Rahmen der Gegenstands-Suche, vor_dem_schirm)."""
    jetzt = time.time() if jetzt is None else jetzt
    if bekannt or not auf_schirm(fx, fy, flaechen): return False
    lief_t, gesicht_t = SICHT.get("schirm_lief_t", 0.0) or 0.0, SICHT.get("schirm_gesicht_t", 0.0) or 0.0
    laeuft = jetzt - lief_t < SCHIRM_LAEUFT_S or (jetzt - gesicht_t < 5.0 and jetzt - lief_t < SCHIRM_FOLGE_S)
    if not laeuft: return False
    return not vor_dem_schirm(fx, fy, flaechen, dinge_, menschen_klasse)


def wer_auf_bild(sekunden=3.0, bilder=6, breite=1280, quelle=None):
    """Auf Zuruf: Wen erkennt Momo gerade im Kamerabild, auch auf einem
    Telefon, Tablet oder Bildschirm? Ohne Zuruf bleiben Gesichter auf Bildschirmen unbeachtet (keine Besucher).
    Schaut dafür genauer hin als die laufende Erkennung: größeres Bild (Gesichter auf einem Telefon sind klein), mehrere
    Bilder, alle Gesichter. Nichts wird gespeichert; erkannt werden nur Menschen, die Momo schon kennt.
    quelle(): liefert ein JPEG (für Prüfungen), sonst die Kamera.
    → {"gesichter": [{"name": Name oder None, "wert": Ähnlichkeit, "schirm": bool, "groesse": Bildanteil}], "bilder": n}
      oder {"fehler": Text}."""
    import cv2, numpy as np
    if GAST: return {"fehler": "gast"}
    m, sf = modell_holen(YUNET), modell_holen(SFACE)
    if not m or not sf: return {"fehler": "modell"}
    rec = cv2.FaceRecognizerSF.create(sf, "")
    det, fl, funde, n_bilder, letzte = None, schirme(), {}, 0, None
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende and n_bilder < bilder:
        jpg = quelle() if quelle else kam.LETZTES.get("bild")
        if not jpg or jpg is letzte:
            time.sleep(0.1); continue
        letzte = jpg
        img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        if img is None: continue
        h0, w0 = img.shape[:2]
        if w0 > breite: img = cv2.resize(img, (breite, int(h0 * breite / w0)))
        h, w = img.shape[:2]
        if det is None or det.getInputSize() != (w, h): det = cv2.FaceDetectorYN.create(m, "", (w, h), score_threshold=0.6)
        _, faces = det.detect(img)
        n_bilder += 1
        for z in (faces if faces is not None else []):
            if z[2] < 36: continue                              # unter 36 Bildpunkten Breite taugt das Merkmal nichts
            v = rec.feature(rec.alignCrop(img, z)).ravel().astype(np.float32)
            v /= (np.linalg.norm(v) + 1e-9)
            name, wert = _vergleichen(v)
            cx, cy = (float(z[0]) + float(z[2]) / 2) / w, (float(z[1]) + float(z[3]) / 2) / h
            k = (round(cx * 8), round(cy * 8))                  # dasselbe Gesicht über mehrere Bilder: grobe Stelle im Bild
            alt = funde.get(k)
            if alt is None or wert > alt["wert"]:
                funde[k] = {"name": name if name and wert >= GLEICH else None, "wert": round(float(wert), 2), "schirm": bool(fl and auf_schirm(cx, cy, fl)),
                            "groesse": round(float(z[2]) / w, 3)}
    return {"gesichter": sorted(funde.values(), key=lambda g: -g["groesse"]), "bilder": n_bilder}


def auf_schirm(cx, cy, flaechen, rand=SCHIRM_RAND):
    """Liegt der Punkt (Bildanteile 0…1) auf einem der Bildschirme (Mitte x/y, Breite b, Höhe h)?"""
    return any(abs(cx - f["x"]) <= f["b"] / 2 + rand and abs(cy - f["y"]) <= f["h"] / 2 + rand for f in flaechen)


def schirme():
    """Zuletzt gesehene Bildschirme, solange sie noch gelten."""
    return SICHT.get("schirme") or [] if time.time() - SICHT.get("schirm_t", 0) < SCHIRM_HALTEN else []


def schirm_laeuft(max_alter=60.0):
    """True, wenn eben noch ein Gesicht auf einem Bildschirm zu sehen war: dort läuft ein Film oder Video."""
    return time.time() - SICHT.get("schirm_gesicht_t", 0) < max_alter


def schaut_an(max_alter=3.0):
    """True, wenn die Person Momo in den letzten Sekunden angesehen hat (Gesicht von vorn). Wer mit jemand anderem im
    Raum redet, schaut meist woanders hin."""
    return time.time() - SICHT.get("frontal_t", 0) < max_alter


def schaut_her(max_alter=2.0, min_groesse=0.10):
    """True, wenn gerade eine Person nah genug vor Momo ist (für Antworten ohne Weckwort)."""
    g = SICHT["gesicht"]
    return bool(g and time.time() - g["t"] < max_alter and g["groesse"] >= min_groesse)


def handy_gesehen(max_alter=90.0):
    """True, wenn der Gegenstands-Erkenner in den letzten max_alter Sekunden ein Handy im Bild gefunden hat."""
    return time.time() - SICHT.get("handy_t", 0) < max_alter


def bekannt_nah(max_alter=30.0):
    """True, wenn in den letzten max_alter Sekunden ein bekannter Mensch erkannt wurde und jemand nah vor Momo stand (nicht auf einem
    Bildschirm). Zählt als Beleg für einen im Ton erkannten Namen, auch wenn der Mensch Momo gerade nicht ansieht."""
    jetzt = time.time()
    return jetzt - SICHT.get("bekannt_t", 0) < max_alter and jetzt - SICHT.get("nah_t", 0) < max_alter


def war_nah(max_alter=60.0):
    """True, wenn in den letzten max_alter Sekunden ein Mensch nah vor Momo stand (Gesicht mindestens NAH_GROESSE breit, nicht
    auf einem Bildschirm). Gilt auch, wenn das Gesicht jetzt verdeckt ist: wer Momo etwas vor die Kamera hält, verdeckt sich
    damit selbst."""
    return time.time() - SICHT.get("nah_t", 0) < max_alter


def _sicher(gesicht_senden, ereignis, erkannt, neu, bewegung, weitere=None):
    while True:                                   # ein Fehler darf das Sehen nicht dauerhaft abschalten
        try:
            schleife(gesicht_senden, ereignis, erkannt, neu, bewegung, weitere); return
        except Exception as e:
            print("  Sehen: Fehler, starte neu:", repr(e)); time.sleep(2)


def starten(gesicht_senden, ereignis=lambda *a: None, erkannt=None, gast=False, neu=None, bewegung=None, weitere=None):
    """weitere(name): Rückruf, wenn neben dem Angeschauten noch ein bekannter Mensch erkannt wird."""
    global GAST
    GAST = gast
    threading.Thread(target=_sicher, args=(gesicht_senden, ereignis, erkannt, neu, bewegung, weitere), daemon=True).start()
    if DINGE_AN: threading.Thread(target=_dinge_faden, args=(gesicht_senden, ereignis), daemon=True).start()
