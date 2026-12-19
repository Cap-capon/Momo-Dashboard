"""Attrappe Feetech-Bus (Antennen): nimmt alles an."""
R_DREHMOMENT, R_SOLL, R_IST = 40, 42, 56
class Bus:
    def __init__(self, port): pass
    def ping(self, i): return True
    def schreiben(self, i, r, d): pass
    def schreiben_u16(self, i, r, w): pass
    def lesen_u16(self, i, r): return 2048
