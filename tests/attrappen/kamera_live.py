"""Attrappe Kamera: liefert je nach steuer.BILD ein leeres Bild, Bewegung oder ein Gesicht (Fotos aus dem OpenCV-Zoo)."""
import os, threading, time
import cv2, numpy as np
import steuer
from http.server import BaseHTTPRequestHandler
LETZTES = {"bild": None, "nr": 0}


class Handler(BaseHTTPRequestHandler):            # momo_blick erbt davon (/strom, /bild.jpg gibt es hier nicht)
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(404); self.end_headers()
NEU = threading.Condition()
CACHE = os.environ.get("MOMO_TEST_CACHE", "")


def _bilder():
    im = cv2.imread(os.path.join(CACHE, "sface_demo.jpg"))
    def ausschnitt(x0, y0, x1, y1): return cv2.resize(im[y0:y1, x0:x1], None, fx=4, fy=4)
    leer = np.full((480, 640, 3), 120, np.uint8)
    b1, b2 = leer.copy(), leer.copy()
    cv2.rectangle(b1, (100, 100), (300, 380), (30, 30, 30), -1); cv2.rectangle(b2, (340, 100), (540, 380), (30, 30, 30), -1)
    j = lambda b: cv2.imencode(".jpg", b)[1].tobytes()
    return {"leer": [j(leer)], "bewegung": [j(b1), j(b2)], "fremd": [j(im[0:512, 0:512])],
            "steffen2": [j(ausschnitt(860, 150, 1000, 300))]}


def lesen(dev, w, h):
    b, i = _bilder(), 0
    while True:
        folge = b[steuer.BILD["art"]]
        with NEU:
            LETZTES["bild"] = folge[i % len(folge)]; LETZTES["nr"] += 1; NEU.notify_all()
        i += 1; time.sleep(0.1)
