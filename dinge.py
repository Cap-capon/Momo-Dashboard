#!/usr/bin/env python3
"""dinge.py – Momo erkennt Gegenstände und den Gesichtsausdruck seines Gegenübers.

Beides auf der CPU, Modelle aus dem OpenCV-Zoo (Apache 2.0), aufgerufen aus sehen.py:
  YOLOX-S  object_detection_yolox_2022nov.onnx                          (36 MB)  80 Gegenstands-Klassen (COCO) mit Rahmen
  FER      facial_expression_recognition_mobilefacenet_2022july.onnx    (4,8 MB) 7 Ausdrücke aus dem ausgerichteten Gesicht
Grenzen: YOLOX kennt nur die 80 Klassen unten (Tasse, Handy, Buch, Stuhl …), nichts anderes. FER kennt sieben Ausdrücke
(wütend, angeekelt, ängstlich, fröhlich, neutral, traurig, überrascht); „schüchtern“ oder „aufgeregt“ kann es nicht.
Nichts davon wird gespeichert: Gegenstände und Ausdruck gelten nur für den Augenblick (Lage-Zeile für das Gehirn).
"""
import json
import os

MODELLE = "/opt/momo/modelle"
YOLOX = f"{MODELLE}/object_detection_yolox_2022nov.onnx"
FER = f"{MODELLE}/facial_expression_recognition_mobilefacenet_2022july.onnx"
URLS = {
    YOLOX: ["https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx",
            "https://github.com/opencv/opencv_zoo/raw/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx"],
    FER: ["https://huggingface.co/opencv/facial_expression_recognition/resolve/main/facial_expression_recognition_mobilefacenet_2022july.onnx",
          "https://github.com/opencv/opencv_zoo/raw/main/models/facial_expression_recognition/facial_expression_recognition_mobilefacenet_2022july.onnx"],
}
MIN_GROESSE = {YOLOX: 30_000_000, FER: 4_000_000}

# COCO-Klassen in der Reihenfolge des Modells, auf Deutsch mit Artikel („eine Tasse“), None = nicht melden
NAMEN = ["ein Mensch", "ein Fahrrad", "ein Auto", "ein Motorrad", "ein Flugzeug", "ein Bus", "ein Zug", "ein Lastwagen",
         "ein Boot", "eine Ampel", "ein Hydrant", "ein Stoppschild", "eine Parkuhr", "eine Bank", "ein Vogel", "eine Katze",
         "ein Hund", "ein Pferd", "ein Schaf", "eine Kuh", "ein Elefant", "ein Bär", "ein Zebra", "eine Giraffe",
         "ein Rucksack", "ein Regenschirm", "eine Handtasche", "eine Krawatte", "ein Koffer", "ein Frisbee", "Ski",
         "ein Snowboard", "ein Ball", "ein Drachen", "ein Baseballschläger", "ein Baseballhandschuh", "ein Skateboard",
         "ein Surfbrett", "ein Tennisschläger", "eine Flasche", "ein Weinglas", "eine Tasse", "eine Gabel", "ein Messer",
         "ein Löffel", "eine Schüssel", "eine Banane", "ein Apfel", "ein belegtes Brot", "eine Orange", "ein Brokkoli",
         "eine Möhre", "ein Hotdog", "eine Pizza", "ein Donut", "ein Kuchen", "ein Stuhl", "ein Sofa", "eine Topfpflanze",
         "ein Bett", "ein Tisch", "eine Toilette", "ein Bildschirm", "ein Laptop", "eine Computermaus", "eine Fernbedienung",
         "eine Tastatur", "ein Handy", "eine Mikrowelle", "ein Backofen", "ein Toaster", "ein Spülbecken", "ein Kühlschrank",
         "ein Buch", "eine Uhr", "eine Vase", "eine Schere", "ein Teddybär", "ein Föhn", "eine Zahnbürste"]
# Dieselben 80 Klassen auf Vietnamesisch (gleiche Reihenfolge wie NAMEN, dort steht die deutsche Bedeutung), für die
# vietnamesische Lage-Zeile des Gehirns. Nicht für Menschen gedacht, darum hier ohne Lautschrift.
NAMEN_VI = ["một người", "một chiếc xe đạp", "một chiếc ô tô", "một chiếc xe máy", "một chiếc máy bay", "một chiếc xe buýt",
            "một đoàn tàu", "một chiếc xe tải", "một chiếc thuyền", "một cột đèn giao thông", "một trụ cứu hỏa", "một biển báo dừng",
            "một đồng hồ đỗ xe", "một cái ghế dài", "một con chim", "một con mèo", "một con chó", "một con ngựa", "một con cừu",
            "một con bò", "một con voi", "một con gấu", "một con ngựa vằn", "một con hươu cao cổ", "một cái ba lô", "một cái ô",
            "một cái túi xách", "một cái cà vạt", "một cái va li", "một cái đĩa ném", "ván trượt tuyết", "một tấm ván trượt tuyết",
            "một quả bóng", "một con diều", "một cây gậy bóng chày", "một cái găng tay bóng chày", "một cái ván trượt",
            "một tấm ván lướt sóng", "một cây vợt tennis", "một cái chai", "một cái ly rượu", "một cái cốc", "một cái nĩa",
            "một con dao", "một cái thìa", "một cái bát", "một quả chuối", "một quả táo", "một cái bánh mì kẹp", "một quả cam",
            "một cây bông cải xanh", "một củ cà rốt", "một cái xúc xích kẹp", "một cái bánh pizza", "một cái bánh vòng",
            "một cái bánh ngọt", "một cái ghế", "một cái ghế sofa", "một chậu cây", "một cái giường", "một cái bàn",
            "một cái bồn cầu", "một cái màn hình", "một cái máy tính xách tay", "một con chuột máy tính", "một cái điều khiển từ xa",
            "một cái bàn phím", "một cái điện thoại", "một cái lò vi sóng", "một cái lò nướng", "một cái máy nướng bánh mì",
            "một cái bồn rửa", "một cái tủ lạnh", "một quyển sách", "một cái đồng hồ", "một cái bình hoa", "một cái kéo",
            "một con gấu bông", "một cái máy sấy tóc", "một cái bàn chải đánh răng"]
AUSDRUECKE_VI = {"wütend": "tức giận", "angeekelt": "khó chịu", "ängstlich": "sợ hãi", "fröhlich": "vui vẻ", "traurig": "buồn",
                 "überrascht": "ngạc nhiên"}
MENSCH = 0
# Möbel und Großes: werden genannt, aber Momo schaut nicht hin (er schaut auf das, was man ihm zeigt)
HINTERGRUND = {"ein Stuhl", "ein Sofa", "ein Bett", "ein Tisch", "eine Toilette", "ein Kühlschrank", "ein Backofen",
               "eine Mikrowelle", "ein Spülbecken", "eine Topfpflanze", "ein Bildschirm", "eine Bank"}
AUSDRUECKE = ["wütend", "angeekelt", "ängstlich", "fröhlich", "neutral", "traurig", "überrascht"]
MIN_SICHER = 0.6                   # MESSEN: ab dieser Sicherheit wird ein Gegenstand gemeldet
MIN_AUSDRUCK = 0.55                # MESSEN: darunter gilt der Ausdruck als „neutral“ (lieber nichts als falsch)


def modell_holen(pfad):
    import urllib.request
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


class Dinge:
    """YOLOX-S: finde(bild_bgr) → [{"name", "klasse", "x", "y", "b", "h", "sicher"}], x/y = Mitte, alles als Bildanteil 0…1."""
    def __init__(self, pfad, groesse=640):
        import cv2, numpy as np
        self.cv2, self.np, self.n = cv2, np, groesse
        self.netz = cv2.dnn.readNet(pfad)
        gitter, schritte = [], []
        for s in (8, 16, 32):
            k = groesse // s
            xv, yv = np.meshgrid(np.arange(k), np.arange(k))
            gitter.append(np.stack((xv, yv), 2).reshape(-1, 2)); schritte.append(np.full((k * k, 1), s))
        self.gitter, self.schritte = np.concatenate(gitter).astype(np.float32), np.concatenate(schritte).astype(np.float32)

    def finde(self, bild):
        cv2, np, n = self.cv2, self.np, self.n
        h, w = bild.shape[:2]
        f = min(n / h, n / w)
        feld = np.full((n, n, 3), 114.0, np.float32)
        feld[:int(h * f), :int(w * f)] = cv2.resize(cv2.cvtColor(bild, cv2.COLOR_BGR2RGB), (int(w * f), int(h * f)))
        self.netz.setInput(np.transpose(feld, (2, 0, 1))[np.newaxis])
        d = self.netz.forward(self.netz.getUnconnectedOutLayersNames())[0][0].copy()
        d[:, :2] = (d[:, :2] + self.gitter) * self.schritte
        d[:, 2:4] = np.exp(d[:, 2:4]) * self.schritte
        werte = d[:, 4:5] * d[:, 5:]
        klasse, sicher = werte.argmax(1), werte.max(1)
        gut = sicher >= MIN_SICHER
        if not gut.any(): return []
        d, klasse, sicher = d[gut], klasse[gut], sicher[gut]
        kasten = np.stack([d[:, 0] - d[:, 2] / 2, d[:, 1] - d[:, 3] / 2, d[:, 2], d[:, 3]], 1)
        bleibt = cv2.dnn.NMSBoxesBatched(kasten.tolist(), sicher.tolist(), klasse.tolist(), MIN_SICHER, 0.5)
        raus = []
        for i in np.array(bleibt).ravel():
            x, y, b, hh = (float(v) / f for v in kasten[i])
            raus.append({"name": NAMEN[int(klasse[i])], "klasse": int(klasse[i]), "sicher": round(float(sicher[i]), 2),
                         "x": (x + b / 2) / w, "y": (y + hh / 2) / h, "b": b / w, "h": hh / h})
        return sorted(raus, key=lambda r: -r["b"] * r["h"])


class Ausdruck:
    """Gesichtsausdruck aus dem Gesicht (YuNet-Zeile mit 5 Merkpunkten): lies(bild_bgr, zeile) → (wort, sicherheit)."""
    VORLAGE = [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]]

    def __init__(self, pfad):
        import cv2, numpy as np
        self.cv2, self.np = cv2, np
        self.netz = cv2.dnn.readNet(pfad)
        self.ziel = np.array(self.VORLAGE, np.float32)

    def lies(self, bild, zeile):
        cv2, np = self.cv2, self.np
        punkte = np.array(zeile[4:14], np.float32).reshape(5, 2)
        m, _ = cv2.estimateAffinePartial2D(punkte, self.ziel, method=cv2.LMEDS)
        if m is None: return "neutral", 0.0
        g = cv2.cvtColor(cv2.warpAffine(bild, m, (112, 112)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        self.netz.setInput(cv2.dnn.blobFromImage((g - 0.5) / 0.5))
        z = self.netz.forward().ravel().astype(np.float64)
        p = np.exp(z - z.max()); p /= p.sum()
        i = int(p.argmax())
        return (AUSDRUECKE[i], float(p[i])) if p[i] >= MIN_AUSDRUCK else ("neutral", float(p[i]))


def wo(x, sprache="de"):
    """Bildanteil 0…1 → Wort aus Momos Sicht (Bild links = Momos linke Seite)."""
    i = 0 if x < 0.36 else 2 if x > 0.64 else 1
    return (("bên trái", "ở giữa", "bên phải") if sprache == "vi" else ("links", "in der Mitte", "rechts"))[i]


# Richtiggestellte Namen. Sagt ein Mensch „Das ist kein Backofen, das ist unser Staubsaugroboter“,
# heißt die Klasse ab dann so. Gilt überall, wo der Erkenner diese Klasse meldet – also auch für einen echten Backofen.
ALIAS_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "dinge_alias.json")
_ALIAS = None


def _alias():
    global _ALIAS
    if _ALIAS is None:
        try: _ALIAS = {str(k).lower(): str(v) for k, v in json.load(open(ALIAS_DATEI, encoding="utf-8")).items()}
        except Exception: _ALIAS = {}
    return _ALIAS


def alias_setzen(alt, neu):
    """alt: Name ohne Artikel („Backofen“), neu: wie gesagt („unser Staubsaugroboter“). → True, wenn der Erkenner alt als Klasse kennt."""
    alt = (alt or "").strip().lower()
    if not alt or not neu or not any(n.split(" ", 1)[-1].lower() == alt for n in NAMEN): return False
    a = _alias(); a[alt] = " ".join(neu.split())[:60]
    try:
        os.makedirs(os.path.dirname(ALIAS_DATEI), exist_ok=True)
        json.dump(a, open(ALIAS_DATEI, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception: pass
    return True


def alias_zuruecknehmen(name, richtig):
    """„Das ist kein Akkuschrauber, das ist ein Ofen“, nachdem „Ofen“ falsch in „Akkuschrauber“ umbenannt wurde:
    name = der falsche neue Name, richtig = die Klasse des Erkenners. → die Klasse, wenn eine Umbenennung zurückgenommen wurde, sonst None."""
    name, richtig = " ".join((name or "").lower().split()), (richtig or "").strip().lower()
    a = _alias()
    for k, v in list(a.items()):
        v_ = " ".join(v.lower().split())
        if k == richtig and (v_ == name or v_.split(" ", 1)[-1] == name):
            del a[k]
            try: json.dump(a, open(ALIAS_DATEI, "w", encoding="utf-8"), ensure_ascii=False)
            except Exception: pass
            return k
    return None


def klasse_bekannt(name):
    """Kennt der Erkenner eine Klasse mit diesem Namen (ohne Artikel)?"""
    return any(n.split(" ", 1)[-1].lower() == (name or "").strip().lower() for n in NAMEN)


def nenne(name):
    """Name einer Klasse, wie Momo sie nennt: der richtiggestellte Name, sonst der des Erkenners."""
    return _alias().get(name.split(" ", 1)[-1].lower(), name)


def satz(dinge, hoechstens=5, sprache="de"):
    """Liste der Gegenstände als kurzer Text für das Gehirn: „eine Tasse (links), ein Handy (in der Mitte)“."""
    gesehen, teile = set(), []
    for d in dinge:
        if d["klasse"] == MENSCH or d["name"] in gesehen: continue
        gesehen.add(d["name"]); teile.append(f"{NAMEN_VI[d['klasse']] if sprache == 'vi' else nenne(d['name'])} ({wo(d['x'], sprache)})")
        if len(teile) >= hoechstens: break
    return ", ".join(teile)
