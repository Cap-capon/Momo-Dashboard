#!/usr/bin/env python3
"""weckwort_training.py – trainiert die Namens-Erkennung „Momo“ (momo_weckwort.npz für weckwort.py).

Daten: künstlich erzeugte Sprachproben (Pocket TTS, 23 Stimmen, Deutsch und Englisch), siehe Ordner roh/:
  pos_*   Rufe mit „Momo“            verw_*  ähnlich klingende Wörter (Mama, Mono, Moment …)       neg_*  Sätze ohne „Momo“
Daraus werden Szenen gemischt (Hintergrund-Sprache, Rauschen, Hall, Tempo, Lautstärke) und mit denselben Merkmalen wie im
Betrieb (weckwort.Merkmale) in Fenster von 1,28 s zerlegt. Geprüft wird mit Stimmen, die im Training nicht vorkommen.

  GEGEN=<ordner>      Merkmale von Geräuschen und Musik (weckwort_gegenbeispiele.py merkmale …): musan_*.npz (MUSAN, Teil „noise“,
                      freie Lizenzen), musik_lern_*.npz und servo_lern_*.npz (künstlich erzeugt); zum Prüfen *_pruef_*.npz und, wenn
                      vorhanden, jamalt_*.npz (gesungene Musik, nur zum Prüfen, nie zum Lernen).
  GEGEN_TON=<ordner>  dieselben MUSAN-Geräusche als WAV: werden unter Rufe und Sätze gemischt (Ruf bei laufender Musik).
Ohne GEGEN läuft das Training wie am 13.11.

Aufruf:  python3 weckwort_training.py <ordner mit roh/ und den beiden .onnx> <ziel.npz>     (ALT=<altes.npz> prüft das alte Netz mit)
Grenze: Alle Stimmen sind künstlich. Trefferquote und Fehlalarme am echten Mikrofon müssen am Gerät gemessen werden.
"""
import os, sys, re, glob, random, time
import numpy as np

ORDNER, ZIEL = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weckwort as W
W.laden(ORDNER)                                            # lädt Mel- und Merkmal-Modell (das Netz gibt es noch nicht)
random.seed(7); np.random.seed(7)
RATE = 16000
PRUEF = {"vera", "paul", "jane", "michael", "eve"}         # diese Stimmen sieht das Training nie
GEGEN, GEGEN_TON = os.environ.get("GEGEN", ""), os.environ.get("GEGEN_TON", "")
KULISSE = []                                               # Geräusche und Musik als Ton (float32, 16 kHz) zum Untermischen
AM_ENDE = {"de": {0, 1, 2, 3, 4, 5, 6, 8, 11}, "en": {0, 1, 2, 3, 5}}      # Rufe, in denen „Momo“ das letzte Wort ist


def kuerzen(x):
    """Stille vorn und hinten abschneiden."""
    e = np.convolve(np.abs(x), np.ones(320) / 320, "same")
    i = np.where(e > 0.02 * e.max())[0]
    return x[max(0, i[0] - 320): i[-1] + 480] if len(i) else x


def laden():
    d = {"pos": [], "verw": [], "neg": []}
    for f in sorted(glob.glob(os.path.join(ORDNER, "roh", "*.npy"))):
        m = re.match(r"(pos|verw|neg)_(ge|de|en)_(.+)_(\d+)\.npy", os.path.basename(f))
        if not m: continue
        x = kuerzen(np.load(f).astype(np.float32))
        if len(x) < 1600: continue
        x = x / (np.abs(x).max() + 1e-6) * 0.5
        d[m.group(1)].append(dict(x=x, sprache="de" if m.group(2) in ("ge", "de") else "en", stimme=m.group(3), nr=int(m.group(4))))
    return d


def tempo(x, f):
    n = int(len(x) / f)
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def hall(x):
    n = int(RATE * random.uniform(0.15, 0.45))
    ir = np.random.randn(n).astype(np.float32) * np.exp(-np.linspace(0, random.uniform(5, 9), n)); ir[0] = 1.0
    y = np.convolve(x, ir)[:len(x) + n // 2]
    return (y / (np.abs(y).max() + 1e-6) * np.abs(x).max()).astype(np.float32)


def rauschen(n):
    w = np.random.randn(n).astype(np.float32)
    if random.random() < 0.5: w = np.cumsum(w); w -= w.mean(); w = np.convolve(w, [1, -0.97])[:n]      # dunkleres Rauschen
    return w / (np.abs(w).max() + 1e-6)


def veraendern(x):
    x = tempo(x, random.uniform(0.88, 1.12))
    if random.random() < 0.4: x = hall(x)
    return x * random.uniform(0.25, 1.0)


def szene(wort, vorher, nachher, laerm):
    """Baut eine Szene. wort=None: nur Hintergrund. → (Ton int16, Ende des Wortes in s oder None)"""
    teile, t_ende = [], None
    if vorher is not None: teile.append(veraendern(vorher)[-int(RATE * random.uniform(0.8, 2.0)):] * random.uniform(0.5, 1.0))
    teile.append(np.zeros(int(RATE * random.uniform(0.15, 0.6)), np.float32))
    if wort is not None:
        teile.append(veraendern(wort)); t_ende = sum(len(t) for t in teile) / RATE
        if nachher is not None:
            teile.append(np.zeros(int(RATE * random.uniform(0.0, 0.15)), np.float32))
            teile.append(veraendern(nachher)[:int(RATE * 0.8)])
    teile.append(np.zeros(int(RATE * 0.45), np.float32))
    x = np.concatenate(teile)
    if laerm is not None:                                   # durchgehende Hintergrund-Sprache (Fernseher) unter allem
        l = np.tile(veraendern(laerm), int(len(x) / len(laerm)) + 2)[:len(x)]
        x = x + l * random.uniform(0.15, 0.5)
    if KULISSE and random.random() < 0.4:                    # Musik oder Geräusch darunter (Radio, Servos, Küche), Ruf 3 bis 20 dB lauter
        k = random.choice(KULISSE); a = random.randrange(max(1, len(k) - len(x)))
        k = np.tile(k[a:a + len(x)], int(len(x) / max(1, len(k[a:a + len(x)]))) + 1)[:len(x)]
        pegel = np.sqrt(np.mean(x[np.abs(x) > 0.01] ** 2)) if np.any(np.abs(x) > 0.01) else 0.1
        x = x + k / (np.sqrt(np.mean(k ** 2)) + 1e-6) * pegel * 10 ** (-random.uniform(3, 20) / 20)
    x = x + rauschen(len(x)) * (10 ** (-random.uniform(18, 40) / 20)) * 0.5
    return (np.clip(x, -1, 1) * 32767).astype(np.int16), t_ende


def gegen_laden(wozu):
    """Merkmale der Gegenbeispiele: [(gruppe, name, Merkmale (n,96), VAD (m,))]. wozu: "lern" oder "pruef". MUSAN: jede fünfte Datei
    ist zum Prüfen; die künstlichen haben eigene Gruppen; jamalt (gesungene Musik) ist nur zum Prüfen."""
    aus = []
    for f in sorted(glob.glob(os.path.join(GEGEN, "*.npz"))) if GEGEN else []:
        gruppe = re.sub(r"_\d+\.npz$", "", os.path.basename(f))
        if (gruppe.endswith("_lern") and wozu != "lern") or (gruppe.endswith("_pruef") and wozu != "pruef") or (gruppe == "jamalt" and wozu != "pruef"): continue
        d = np.load(f, allow_pickle=True); ie = iv = 0
        E_, V_ = d["e"], d["v"]                              # einmal laden (jeder Zugriff auf d[...] liest die Datei neu)
        for name, ne, nv in d["namen"]:
            ne, nv = int(ne), int(nv); e, v = E_[ie:ie + ne], V_[iv:iv + nv]; ie += ne; iv += nv
            if gruppe == "musan":
                pruef = int(re.sub(r"\D", "", name)[-4:] or 0) % 5 == 0
                if pruef != (wozu == "pruef"): continue
            aus.append((gruppe.replace("_lern", "").replace("_pruef", ""), name, e, v))
    return aus


def gegen_fenster(liste, schritt=3):
    """Alle Fenster (16 Schritte = 1,28 s) aus den Gegenbeispielen, jedes schritt-te."""
    X = [e[i:i + W.FENSTER].reshape(-1) for _, _, e, _ in liste for i in range(0, len(e) - W.FENSTER + 1, schritt)]
    return np.array(X, np.float32) if X else np.zeros((0, W.FENSTER * 96), np.float32)


def kulisse_laden(n=160):
    """Ton zum Untermischen: MUSAN-Geräusche (nur Lern-Dateien) und frisch erzeugte Musik und Servo-Geräusche."""
    import soundfile as sf
    rg = np.random.default_rng(21)
    fs = [f for f in sorted(glob.glob(os.path.join(GEGEN_TON, "*", "*.wav"))) if int(re.sub(r"\D", "", os.path.basename(f))[-4:] or 0) % 5 != 0]
    random.shuffle(fs)
    for f in fs[:n]:
        x, sr = sf.read(f, dtype="float32")
        if sr == RATE and len(x) > RATE * 2: KULISSE.append((x.mean(1) if x.ndim > 1 else x)[:RATE * 20])
    try:
        import weckwort_gegenbeispiele as G
        for _ in range(40): KULISSE.append(G.musik(15, rg)); KULISSE.append(G.servo(15, rg))
    except Exception as e: print("  künstliche Kulisse fehlt:", repr(e)[:80])


def p_netz(X, netz):
    return 1 / (1 + np.exp(-(np.maximum(0, ((X - netz["mittel"]) / netz["streu"]) @ netz["w1"] + netz["b1"]) @ netz["w2"] + netz["b2"])))


def gegen_pruefen(netz, schwelle=None, folge=2, sperre=1.5, sprache_s=2.0, vad_ab=0.3):
    """Fehlalarme je Stunde auf fremden Geräuschen und fremder Musik, wie im Betrieb gezählt (FOLGE Schritte in Folge, SPERRE).
    Zweite Zahl: nur Treffer, bei denen die Sprach-Erkennung in den 2 s davor Sprache gehört hat."""
    schwelle = W.SCHWELLE if schwelle is None else schwelle
    je = {}
    for gruppe, name, e, v in gegen_laden("pruef"):
        if len(e) < W.FENSTER: continue
        X = np.array([e[i:i + W.FENSTER].reshape(-1) for i in range(len(e) - W.FENSTER + 1)], np.float32)
        p = p_netz(X, netz) >= schwelle
        t_letzt, f, alle, mit = -1e9, 0, 0, 0
        for i, an in enumerate(p):
            f = f + 1 if an else 0
            t = (i + W.FENSTER) * W.SCHRITT / RATE
            if f >= folge and t - t_letzt > sperre:
                t_letzt = t; alle += 1
                a, b = int(max(0, t - sprache_s) * RATE / 512), int(t * RATE / 512) + 1
                if len(v[a:b]) and float(v[a:b].max()) >= vad_ab: mit += 1
        g = je.setdefault(gruppe, [0.0, 0, 0]); g[0] += len(e) * W.SCHRITT / RATE / 3600; g[1] += alle; g[2] += mit
    return {g: (round(h * 60, 1), n, m, round(n / h, 1) if h else 0.0, round(m / h, 1) if h else 0.0) for g, (h, n, m) in je.items()}


def fenster(pcm):
    """Alle Fenster der Szene: [(Zeit des Schritts in s, Merkmale 16×96 flach)]."""
    m, f, aus, t = W.Merkmale(), [np.zeros(96, np.float32)] * W.FENSTER, [], 0.0
    for e in m.fuettern(pcm):
        f = f[1:] + [e]; t += W.SCHRITT / RATE
        aus.append((t, np.concatenate(f)))
    return aus


def beispiele(d, stimmen, n_pos, n_neg):
    pos = [c for c in d["pos"] if c["stimme"] in stimmen and c["nr"] in AM_ENDE[c["sprache"]]]
    hint = [c for c in d["neg"] if c["stimme"] in stimmen]
    verw = [c for c in d["verw"] if c["stimme"] in stimmen]
    X, y = [], []
    for _ in range(n_pos):
        c = random.choice(pos)
        pcm, t_e = szene(c["x"], random.choice(hint)["x"] if random.random() < 0.5 else None,
                         random.choice(hint)["x"] if random.random() < 0.5 else None, random.choice(hint)["x"] if random.random() < 0.3 else None)
        for t, v in fenster(pcm):
            if t_e + 0.02 <= t <= t_e + 0.26: X.append(v); y.append(1)
            elif t < t_e - 1.3 and random.random() < 0.15: X.append(v); y.append(0)
    for i in range(n_neg):
        hart = i % 2 == 0                                   # jede zweite Szene mit einem ähnlich klingenden Wort
        c = random.choice(verw if hart else hint)
        pcm, _ = szene(None, c["x"], None, random.choice(hint)["x"] if random.random() < 0.3 else None) if not hart else \
            szene(c["x"], random.choice(hint)["x"] if random.random() < 0.5 else None, random.choice(hint)["x"] if random.random() < 0.5 else None,
                  random.choice(hint)["x"] if random.random() < 0.3 else None)
        for t, v in fenster(pcm):
            if hart or random.random() < 0.5: X.append(v); y.append(0)
    return np.array(X, np.float32), np.array(y)


def netz_trainieren(X, y):
    from sklearn.neural_network import MLPClassifier
    mittel, streu = X.mean(0), X.std(0) + 1e-3
    p = np.where(y == 1)[0]; n = np.where(y == 0)[0]
    idx = np.concatenate([n, np.random.choice(p, max(len(p), len(n) // 3))]); np.random.shuffle(idx)      # Rufe häufiger zeigen
    Xn = ((X[idx] - mittel) / streu).astype(np.float32)        # nur eine Kopie im Speicher (mit den Geräusch-Fenstern sind es über 130 000)
    m = MLPClassifier(hidden_layer_sizes=(48,), alpha=3e-3, max_iter=120, early_stopping=True, random_state=7)
    m.fit(Xn, y[idx]); del Xn
    return dict(mittel=mittel.astype(np.float32), streu=streu.astype(np.float32), w1=m.coefs_[0].astype(np.float32), b1=m.intercepts_[0].astype(np.float32),
                w2=m.coefs_[1][:, 0].astype(np.float32), b2=np.float32(m.intercepts_[1][0]))


def pruefen(d, netz, schwellen=(0.6, 0.8, 0.95)):
    """Fremde Stimmen: Trefferquote je Ruf (Name am Ende / am Satzanfang, ruhig / mit Hintergrund-Sprache) und Fehlalarme."""
    W._NETZ = netz
    pos = [c for c in d["pos"] if c["stimme"] in PRUEF]
    hint = [c for c in d["neg"] if c["stimme"] in PRUEF]
    verw = [c for c in d["verw"] if c["stimme"] in PRUEF]
    erg = {}
    for name, auswahl, laut in (("Name am Ende, ruhig", lambda c: c["nr"] in AM_ENDE[c["sprache"]], False),
                                ("Name am Satzanfang, ruhig", lambda c: c["nr"] not in AM_ENDE[c["sprache"]], False),
                                ("Name am Ende, Fernseher läuft", lambda c: c["nr"] in AM_ENDE[c["sprache"]], True),
                                ("Name am Satzanfang, Fernseher läuft", lambda c: c["nr"] not in AM_ENDE[c["sprache"]], True)):
        werte = []
        for c in [c for c in pos if auswahl(c)]:
            for _ in range(3):
                pcm, _t = szene(c["x"], random.choice(hint)["x"] if random.random() < 0.5 else None, None, random.choice(hint)["x"] if laut else None)
                werte.append([any([W.Strom(th).gehoert(pcm)]) for th in schwellen])
        erg[name] = (len(werte), [round(float(np.mean([w[k] for w in werte])), 3) for k in range(len(schwellen))])
    # Fehlalarme: alles ohne „Momo“ hintereinander, mit Sperre wie im Betrieb
    dauer, alarme, alarme_verw, falsch = 0.0, [0] * len(schwellen), [0] * len(schwellen), {}
    for art, liste in (("neg", hint), ("verw", verw)):
        for c in liste:
            for _ in range(3):
                pcm, _t = szene(None, c["x"], None, random.choice(hint)["x"] if random.random() < 0.4 else None) if art == "neg" else \
                    szene(c["x"], random.choice(hint)["x"] if random.random() < 0.5 else None, None, None)
                dauer += len(pcm) / RATE
                for k, th in enumerate(schwellen):
                    if W.Strom(th).gehoert(pcm):
                        if art == "neg": alarme[k] += 1; falsch[("Satz", c["sprache"], c["nr"])] = falsch.get(("Satz", c["sprache"], c["nr"]), 0) + (k == 1)
                        else: alarme_verw[k] += 1; falsch[("Wort", c["sprache"], c["nr"])] = falsch.get(("Wort", c["sprache"], c["nr"]), 0) + (k == 1)
    erg["Sätze ohne Momo"] = (len(hint) * 3, alarme)
    erg["ähnliche Wörter (Mama, Mono, Moment …)"] = (len(verw) * 3, alarme_verw)
    erg["Dauer ohne Momo (min)"] = round(dauer / 60, 1)
    erg["häufigste Fehlalarme (Art, Sprache, Nr.: Anzahl bei mittlerer Schwelle)"] = sorted(((v, k) for k, v in falsch.items() if v), reverse=True)[:8]
    return erg


if __name__ == "__main__":
    t0 = time.monotonic()
    d = laden()
    alle = sorted({c["stimme"] for c in d["pos"]}); lern = [s for s in alle if s not in PRUEF]
    print(f"Proben: {len(d['pos'])} Rufe, {len(d['verw'])} ähnliche Wörter, {len(d['neg'])} Sätze; Stimmen: {len(lern)} zum Lernen, {len(alle) - len(lern)} zum Prüfen", flush=True)
    n_pos, n_neg = int(os.environ.get("N_POS", "2200")), int(os.environ.get("N_NEG", "2600"))
    if os.environ.get("ALT"):
        alt = dict(np.load(os.environ["ALT"]))
        print("Altes Netz auf fremden Geräuschen (min, Fehlalarme, davon mit Sprache laut VAD, je Stunde, je Stunde mit Sprache):", gegen_pruefen(alt), flush=True)
    if GEGEN_TON: kulisse_laden(); print(f"Kulisse zum Untermischen: {len(KULISSE)} Stücke", flush=True)
    X, y = beispiele(d, set(lern), n_pos, n_neg)
    Xg = gegen_fenster(gegen_laden("lern"))
    if len(Xg): X = np.concatenate([X, Xg]); y = np.concatenate([y, np.zeros(len(Xg), int)])
    print(f"Fenster: {int(y.sum())} mit Momo, {int((y == 0).sum())} ohne, davon {len(Xg)} aus Geräuschen und Musik ({time.monotonic() - t0:.0f} s)", flush=True)
    netz = netz_trainieren(X, y)
    # Schwere Fälle nachlernen: neue Szenen ohne „Momo“ durchs Netz schicken; alles, was es fälschlich für „Momo“ hält,
    # kommt mehrfach in die Lerndaten. Zwei Runden.
    for runde in range(int(os.environ.get("RUNDEN", "2"))):
        W._NETZ = netz
        Xn, yn = beispiele(d, set(lern), 0, int(n_neg * 0.8))
        p = 1 / (1 + np.exp(-(np.maximum(0, ((Xn - netz["mittel"]) / netz["streu"]) @ netz["w1"] + netz["b1"]) @ netz["w2"] + netz["b2"])))
        schwer = Xn[p > 0.15]
        schwer_g = Xg[p_netz(Xg, netz) > 0.15] if len(Xg) else Xg      # was es bei Geräuschen und Musik noch für „Momo“ hält
        print(f"Runde {runde + 1}: {len(schwer)} schwere Fenster von {len(Xn)}, {len(schwer_g)} von {len(Xg)} aus Geräuschen und Musik ({time.monotonic() - t0:.0f} s)", flush=True)
        X = np.concatenate([X, Xn[np.random.rand(len(Xn)) < 0.3]] + [schwer] * 6 + [schwer_g] * 6); y = np.concatenate([y, np.zeros(len(X) - len(y), int)])
        netz = netz_trainieren(X, y)
    np.savez(ZIEL, **netz)
    print(f"Netz gespeichert: {ZIEL} ({os.path.getsize(ZIEL) // 1024} kB, {time.monotonic() - t0:.0f} s)", flush=True)
    erg = pruefen(d, netz)
    print("Prüfung mit fremden Stimmen, zwei Schritte in Folge, Schwellen 0,6 / 0,8 / 0,95:")
    for k, v in erg.items(): print("  ", k, v)
    if GEGEN:
        print("Fremde Geräusche und Musik (min, Fehlalarme, davon mit Sprache laut VAD, je Stunde, je Stunde mit Sprache), Schwelle", W.SCHWELLE)
        for k, v in gegen_pruefen(netz).items(): print("  ", k, v)
