"""Stur und Seele: nicht verarschen lassen, stur im Gesicht zeigen; selbstbewusst, grundfröhlich."""
import os, sys
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gespraech as g
fehler = 0
def check(name, ok, info=""):
    global fehler; fehler += not ok; print(("ok    " if ok else "FEHLT ") + name, "" if ok else info)

check("[stur] erkannt", bool(g.STUR.match("[stur] Nö. Netter Versuch.")) and bool(g.STUR.match(" [Stur] Nein.")) and not g.STUR.match("Ich bin stur."))
check("[stur] zeigt das Gesicht „veraergert“", g.gefuehl("[stur] Nö.") == "veraergert", g.gefuehl("[stur] Nö."))
check("[stur] wird nicht vorgelesen", g.sauber("[stur] Nö. Netter Versuch.") == "Nö. Netter Versuch.", g.sauber("[stur] Nö. Netter Versuch."))
check("[stur] steht in den Gefühls-Marken des Systemtexts", "[stur]" in g.GEFUEHLE and "[stur]" in g.SYSTEM)
seele = g.SEELE_TEXT
for wort in ("Grundfröhlich", "Selbstbewusst", "zwei und mit vier Beinen", "Fällst du hin", "verarschen", "[stur]", "Du spürst deinen Körper", "wirst stur"):
    check(f"Seele: „{wort}“", wort in seele)
check("Seele bleibt ehrlich: Fehler zugeben", "gibst du es locker zu" in seele and "Du sagst die Wahrheit" in seele)
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(1 if fehler else 0)
