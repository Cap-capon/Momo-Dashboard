"""Feetech-Bus (STS3215 / STS3032) ohne fremde SDK: Ping, Lesen, Schreiben.
Läuft auf Pi und Jetson gleich. Nur pyserial nötig (pip install pyserial).

Protokoll (Feetech SMS/STS, 1 000 000 Baud, 8N1, Halbduplex über den Bus-Adapter):
  Paket:  FF FF ID LEN INSTR PARAM… CHK      CHK = ~(ID + LEN + INSTR + PARAM…) & 0xFF
  Antwort: FF FF ID LEN ERR  PARAM… CHK
Register (Adresse, Bytes, Bedeutung):
  0x03  2  Modellnummer                       0x05  1  ID (EPROM, vorher 0x37 = 0 entsperren)
  0x28  1  Drehmoment an (1) / aus (0)        0x2A  2  Sollposition 0…4095 (2048 = Mitte)
  0x38  2  Istposition                        0x3E  1  Spannung in 0,1 V
  0x3F  1  Temperatur in °C                   0x37  1  EPROM-Sperre (0 offen, 1 gesperrt)
  0x3C  2  Istlast (Bit 10 = Richtung)
"""
import sys
import time

try:
    import serial
except ImportError:
    sys.exit("pyserial fehlt:  pip3 install pyserial")

PING, READ, WRITE = 0x01, 0x02, 0x03
R_MODELL, R_ID, R_EPROM, R_DREHMOMENT, R_SOLL, R_IST, R_LAST, R_SPANNUNG, R_TEMP = 0x03, 0x05, 0x37, 0x28, 0x2A, 0x38, 0x3C, 0x3E, 0x3F
MODELLE = {777: "STS3215", 521: "STS3032", 2825: "STS3250 (nicht im Momo)"}


class Bus:
    def __init__(self, port, baud=1000000, timeout=0.05):
        try:
            self.s = serial.Serial(port, baud, timeout=timeout)
        except serial.SerialException as e:
            sys.exit(f"Port {port} geht nicht auf: {e}\n"
                     f"  Pi: ls /dev/ttyACM*   Jetson: ls /dev/ttyACM*   (Bus-Adapter, Jumper H4 auf B)\n"
                     f"  Rechte: sudo usermod -aG dialout $USER, dann neu anmelden")

    def _senden(self, sid, instr, params=()):
        p = bytes(params)
        chk = (~(sid + len(p) + 2 + instr + sum(p))) & 0xFF
        self.s.reset_input_buffer()
        self.s.write(bytes([0xFF, 0xFF, sid, len(p) + 2, instr]) + p + bytes([chk]))

    def _antwort(self):
        kopf = self.s.read(4)
        if len(kopf) < 4 or kopf[0:2] != b"\xff\xff":
            return None
        sid, laenge = kopf[2], kopf[3]
        rest = self.s.read(laenge)
        if len(rest) < laenge:
            return None
        err, params, chk = rest[0], rest[1:-1], rest[-1]
        if chk != ((~(sid + laenge + err + sum(params))) & 0xFF):
            return None
        return sid, err, params

    def ping(self, sid):
        self._senden(sid, PING)
        a = self._antwort()
        return a is not None and a[0] == sid

    def lesen(self, sid, reg, n):
        self._senden(sid, READ, [reg, n])
        a = self._antwort()
        if a is None or a[0] != sid or len(a[2]) != n:
            return None
        return a[2]

    def lesen_u8(self, sid, reg):
        b = self.lesen(sid, reg, 1)
        return None if b is None else b[0]

    def lesen_u16(self, sid, reg):
        b = self.lesen(sid, reg, 2)
        return None if b is None else b[0] | (b[1] << 8)

    def schreiben(self, sid, reg, werte):
        self._senden(sid, WRITE, [reg] + list(werte))
        a = self._antwort()
        return a is not None and a[0] == sid and a[1] == 0

    def schreiben_u16(self, sid, reg, wert):
        return self.schreiben(sid, reg, [wert & 0xFF, (wert >> 8) & 0xFF])

    def status(self, sid):
        """Alles, was man beim Einrichten wissen will. None-Felder = keine Antwort."""
        m = self.lesen_u16(sid, R_MODELL)
        return dict(id=sid, modell=MODELLE.get(m, f"unbekannt ({m})"), modell_nr=m,
                    position=self.lesen_u16(sid, R_IST),
                    spannung=(self.lesen_u8(sid, R_SPANNUNG) or 0) / 10.0,
                    temperatur=self.lesen_u8(sid, R_TEMP))

    def id_setzen(self, alt, neu):
        """Nur mit EINEM Servo am Bus benutzen. EPROM entsperren, ID schreiben, sperren."""
        if not self.ping(alt):
            return False, f"ID {alt} antwortet nicht"
        if self.ping(neu) and neu != alt:
            return False, f"ID {neu} ist schon belegt: Servo abstecken, sonst gibt es Doppelgänger"
        if not self.schreiben(alt, R_EPROM, [0]):
            return False, "EPROM entsperren fehlgeschlagen"
        if not self.schreiben(alt, R_ID, [neu]):
            return False, "ID schreiben fehlgeschlagen"
        time.sleep(0.05)
        self.schreiben(neu, R_EPROM, [1])
        return self.ping(neu), f"Servo meldet sich jetzt als {neu}" if self.ping(neu) else "neue ID antwortet nicht"

    def mitte(self, sid):
        """Drehmoment an, auf 2048 fahren, Ergebnis zurückgeben."""
        self.schreiben(sid, R_DREHMOMENT, [1])
        self.schreiben_u16(sid, R_SOLL, 2048)
        time.sleep(1.5)
        return self.lesen_u16(sid, R_IST)

    def grad(self, pos):
        """Position 0…4095 → Grad relativ zur Mitte (STS: 360° auf 4096 Schritte)."""
        return None if pos is None else (pos - 2048) * 360.0 / 4096.0
