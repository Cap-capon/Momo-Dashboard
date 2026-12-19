#!/usr/bin/env python3
"""ereignisse.py – Husten, Niesen und Lachen im Ton erkennen, bevor Whisper daraus Wörter macht.

Anlass.

Modell: YAMNet (Google, AudioSet, 521 Klassen, Apache 2.0), ONNX-Export audiomagic/yamnet-onnx (tf2onnx, Gewichte unverändert,
Mel-Vorverarbeitung im Graphen; sha256 d3835ffbbd4a1bb3e777f0ca217b5007907f5171dd5d17c4236b95b2af8f908e). Liegt neben dieser Datei
(yamnet.onnx, Lizenz yamnet_LIZENZ.txt), 16 MB, CPU. Eingang: 16 kHz mono float, Ausgang je 0,96 s ein Wert je Klasse.
Geprüft: ESC-50 Teil 1 (1000 Clips, ohne Whisper-Text) – Husten 19/22, Niesen 13/23
(3 weitere als Husten), Lachen 12/22 (3 als Husten/Niesen); andere Geräusche 35/933 ausgelöst (meist Atmen als Niesen, Baby-
Weinen als Lachen); 405 Stücke gesprochener Sprache (LibriSpeech, 1,5 und 3 s) 0-mal. Am Gerät nicht gemessen (# MESSEN).
"""
import os
import numpy as np

ORTE = ["/opt/momo/modelle", os.path.dirname(os.path.abspath(__file__))]
# Klassen-Nummern aus yamnet_class_map.csv (AudioSet): 0 Speech, 1 Child speech; 13 Laughter, 14 Baby laughter, 15 Giggle,
# 16 Snicker, 17 Belly laugh; 42 Cough, 43 Throat clearing; 44 Sneeze
KLASSEN = {"sprache": (0, 1), "lachen": (13, 14, 15, 16, 17), "husten": (42, 43), "niesen": (44,),
           "klingel": (384, 385),
           "musik": (132,)}
# Instrumente. Gruppen aus yamnet_class_map.csv: 134 Plucked string instrument, 135 Guitar, 138 Acoustic guitar, 139 Steel guitar,
# 140 Tapping, 141 Strum; 136 Electric guitar; 137 Bass guitar; 142 Banjo; 144 Mandolin; 146 Ukulele; 147 Keyboard (musical), 148 Piano,
# 149 Electric piano, 155 Harpsichord; 150–152 Organ; 153 Synthesizer, 154 Sampler; 156 Percussion, 157 Drum kit, 159 Drum,
# 160–163 Snare/Rimshot/Drum roll/Bass drum, 166 Cymbal, 167 Hi-hat; 174–177 Mallet percussion, Marimba, Glockenspiel, Vibraphone;
# 180 Brass, 182 Trumpet; 183 Trombone; 184 Bowed string, 186 Violin, 187 Pizzicato; 188 Cello; 189 Double bass; 191 Flute;
# 192 Saxophone; 193 Clarinet; 194 Harp; 203 Harmonica; 204 Accordion; 24 Singing, 25 Choir.
INSTRUMENTE = {"gitarre": (134, 135, 138, 139, 140, 141), "e_gitarre": (136,), "bassgitarre": (137,), "banjo": (142,), "mandoline": (144,),
               "ukulele": (146,), "klavier": (147, 148, 149, 155), "orgel": (150, 151, 152), "keyboard": (153, 154),
               "schlagzeug": (156, 157, 159, 160, 161, 162, 163, 166, 167), "xylophon": (174, 175, 176, 177), "trompete": (180, 182),
               "posaune": (183,), "geige": (184, 186, 187), "cello": (188,), "kontrabass": (189,), "floete": (191,), "saxophon": (192,),
               "klarinette": (193,), "harfe": (194,), "mundharmonika": (203,), "akkordeon": (204,), "gesang": (24, 25)}
INSTRUMENT_NAME = {"gitarre": "Gitarre", "e_gitarre": "E-Gitarre", "bassgitarre": "Bassgitarre", "banjo": "Banjo", "mandoline": "Mandoline",
                   "ukulele": "Ukulele", "klavier": "Klavier", "orgel": "Orgel", "keyboard": "Keyboard", "schlagzeug": "Schlagzeug",
                   "xylophon": "Xylophon", "trompete": "Trompete", "posaune": "Posaune", "geige": "Geige", "cello": "Cello",
                   "kontrabass": "Kontrabass", "floete": "Flöte", "saxophon": "Saxophon", "klarinette": "Klarinette", "harfe": "Harfe",
                   "mundharmonika": "Mundharmonika", "akkordeon": "Akkordeon", "gesang": "Gesang"}
INSTRUMENT_GRENZE = 0.03                       # höchste Gruppe mindestens so hoch (MESSEN am Gerät)
INSTRUMENT_ABSTAND = 1.3                       # und so viel höher als die zweite Gruppe
GRENZE = float(os.environ.get("MOMO_EREIGNIS_GRENZE", "0.3"))     # ESC-50: 0,3 erkennt Husten 19/22, Niesen 16/23 (MESSEN am Gerät)
MAX_S = 4.0                       # s: längere Abschnitte sind Sprache (ein Husten oder Niesen ist kürzer); spart Rechenzeit
_S = None


def laden():
    """→ True, wenn das Netz bereit ist. Fehlt es, läuft Momo ohne diese Prüfung weiter."""
    global _S
    pfad = next((os.path.join(o, "yamnet.onnx") for o in ORTE if os.path.exists(os.path.join(o, "yamnet.onnx"))), None)
    if not pfad: return False
    import onnxruntime as ort
    o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1
    _S = ort.InferenceSession(pfad, sess_options=o, providers=["CPUExecutionProvider"])
    return True


def werte(pcm, rate=16000, mittel=False):
    """Höchster Wert je Gruppe über alle 0,96-s-Fenster (mittel=True: Mittelwert, für gleichmäßigen Ton wie Musik).
    pcm: S16-Bytes oder float32. → dict oder None (nicht geladen/zu lang)."""
    if _S is None: return None
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768 if isinstance(pcm, (bytes, bytearray)) else np.asarray(pcm, np.float32)
    if rate != 16000 or len(x) == 0 or len(x) > MAX_S * rate: return None
    s = _S.run(None, {"waveform": x})[0]
    s = s.mean(0) if mittel else s.max(0)
    w = {k: float(max(s[i] for i in v)) for k, v in KLASSEN.items()}
    w["instrumente"] = {k: float(max(s[i] for i in v)) for k, v in INSTRUMENTE.items()}
    return w


def instrument(w):
    """Welches Instrument ist im Ton am deutlichsten? → (Schlüssel, Wert) oder None (keins, oder zwei gleichauf).
    Nur sinnvoll, wenn Musik erkannt ist (gespraech.raum_musik_faden)."""
    g = (w or {}).get("instrumente") or {}
    if not g: return None
    rang = sorted(g.items(), key=lambda kv: -kv[1])
    k, v = rang[0]
    zweit = rang[1][1] if len(rang) > 1 else 0.0
    return (k, round(v, 3)) if v >= INSTRUMENT_GRENZE and v >= INSTRUMENT_ABSTAND * zweit else None


def urteil(w, text=""):
    """Husten, Niesen oder Lachen statt eines Satzes? → "husten" | "niesen" | "lachen" | None.
    Husten/Niesen: Wert ab GRENZE und höher als „Sprache“ (gesprochene Sätze lagen bei Sprache 0,9 bis 1,0). Lachen: ab GRENZE und
    höher als Sprache, oder Whisper hat keine echten Wörter („Haha.“) – Lachen enthält Stimme, darum gilt es sonst oft als Sprache."""
    if not w: return None
    ev = max(("husten", "niesen"), key=lambda k: w[k])
    if w[ev] >= GRENZE and w[ev] > w["sprache"]: return ev
    import re
    nur_laute = not re.sub(r"\b(ha|he|hi|hu|ho|hm+|äh|ah|oh)+\b|[\W\d_]", "", (text or "").lower())
    if w["lachen"] >= GRENZE and (w["lachen"] > w["sprache"] or nur_laute): return "lachen"
    return None
