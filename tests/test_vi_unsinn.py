"""Whisper schreibt bei Geräusch einen vietnamesischen Werbesatz, auch im deutschen Durchgang."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sprachbefehl_test as s

fehler = 0
for text, soll in (("Hãy subscribe cho kênh Ghiền Mì Gõ Để không bỏ lỡ những video hấp dẫn", ""),
                   ("Warum siehst du nichts? Ich bin doch da.", "Warum siehst du nichts? Ich bin doch da.")):
    def anfrage(pcm, sprache, **k):
        s.LETZTE.clear(); s.LETZTE.update(logprob=-0.07, roh_sprache="vi" if not soll else "de", text=text); return text
    s._anfrage = anfrage
    ist = s.erkennen(b"\0" * 32000)
    ok = ist == soll; fehler += not ok
    print("ok  " if ok else "FEHLER", repr(ist[:40]))
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(bool(fehler))
