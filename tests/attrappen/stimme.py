"""Attrappe Stimme: gleiche Schnittstelle wie stimme.py, rechnet nicht, hält die Zeiten ein (erster Ton nach 0,4 s,
Rückruf beim_start 0,2 s später = ALSA-Puffer, spricht-Signal während jeder Wiedergabe)."""
import threading, time
import steuer


class Stimme:
    def __init__(self, senden=None, pegel=None, ereignis=None, langsam=False, spricht=None):
        self.senden, self.pegel, self.ev = senden, pegel, spricht
        self.ausgabe = threading.Lock(); self.zuletzt = {}
        self.schnell, self.speicher = not langsam, {"vor dem Laden": 6000, "aufgeräumt": 3000}
        print("Stimme geladen (Attrappe)")

    def freigeben(self): pass

    def aus_cache(self, s): return None

    def einmessen(self, saetze): return 1.0

    def _an(self, an):
        if self.ev:
            if an: self.ev.set()
            else: threading.Timer(0.3, self.ev.clear).start()

    def sprich(self, saetze, spricht=None, beim_start=None):
        quelle = iter(saetze) if isinstance(saetze, list) else iter(saetze.get, None)
        erst = True
        with self.ausgabe:
            self._an(True)
            for s in quelle:
                time.sleep(0.4 if erst else 0.05)
                if erst:
                    erst = False; steuer.log("TON-START", s)
                    if beim_start: threading.Timer(0.2, beim_start).start()
                    else: self.senden({"t": "face", "expr": "spricht"})
                steuer.log("spricht", s)
                for _ in range(4):
                    if self.pegel: self.pegel(0.5)
                    time.sleep(0.05)
            self.senden({"t": "say_end"})
            if self.pegel: self.pegel(None)
            self._an(False)
        self.zuletzt = {"rtf": 0.8, "erster_ton_s": round(0.4, 2), "hakt": False, "audio_s": 1.0}

    def sprich_fest(self, saetze, spricht=None, beim_start=None): self.sprich(list(saetze), spricht, beim_start)

    def sag(self, satz, spricht=None, beim_start=None):
        with self.ausgabe:
            self._an(True); steuer.log("sag", satz); time.sleep(0.3); self._an(False)
