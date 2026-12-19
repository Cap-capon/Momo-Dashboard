#!/usr/bin/env python3
"""wissen.py – Momos Zugänge nach draußen: weitere Sprachmodelle per API („großes Gehirn“) und Internetsuche.

Alles Grundlegende (hören, denken, sprechen, sehen, Menschen erkennen) läuft lokal und hängt nie hieran
(Briefing M7). Hinaus geht immer nur die Sachfrage bzw. der Suchbegriff: bekannte Namen werden vorher ersetzt,
kein Gedächtnis, kein Gesprächsverlauf, keine Bilder, keine Stimme.

Einrichten im Dashboard (Einstellungen, Großes Gehirn) oder mit grosshirn_einrichten.sh (Token unsichtbar, Dateien nur für momo lesbar):
  /opt/momo/wissen/llm_<name>.env   NAME, TYP=openai|anthropic, URL, MODELL, TOKEN, PRIO (kleiner = zuerst), TIMEOUT
     openai    = alles OpenAI-kompatible: vLLM/Ollama auf der Workstation, OpenAI, Mistral, OpenRouter, Groq …
     anthropic = Claude über api.anthropic.com
  /opt/momo/wissen/suche.env        TYP=searxng (URL, ohne Konto, z. B. auf der Workstation) | brave (TOKEN)
  /opt/momo/grosshirn.env           ältere Form (eine Workstation), wird weiter gelesen
"""
import glob, html, json, os, re, time, urllib.error, urllib.parse, urllib.request

ORDNER = "/opt/momo/wissen"
ALT = "/opt/momo/grosshirn.env"
LLMS, SUCHE = [], None
SYSTEM_FRAGE = ("Antworte auf Deutsch, sachlich und richtig, höchstens 120 Wörter, ohne Markdown und ohne Listen. "
                "Wenn du es nicht sicher weißt, sag das.")


def _env(p):
    try:
        return {k.strip(): v.strip() for k, v in (z.split("=", 1) for z in open(p) if "=" in z and not z.lstrip().startswith("#"))}
    except OSError:
        return None


def laden(ordner=None, alt=None):
    """Liest die Zugänge neu ein. → (Anzahl Sprachmodelle, Suche ja/nein)."""
    global LLMS, SUCHE
    ordner, alt = ordner or ORDNER, alt or ALT
    l = [d for d in (_env(p) for p in sorted(glob.glob(os.path.join(ordner, "llm_*.env")))) if d and d.get("URL") and d.get("MODELL")]
    a = _env(alt)
    if a and a.get("URL") and a.get("MODELL") and not any(x["URL"] == a["URL"] for x in l):
        l.append(dict(a, NAME=a.get("NAME", "Workstation"), TYP=a.get("TYP", "openai"), PRIO=a.get("PRIO", "10")))
    LLMS = sorted(l, key=lambda d: int(d.get("PRIO", 50)))
    s = _env(os.path.join(ordner, "suche.env"))
    SUCHE = s if s and (s.get("URL") or s.get("TOKEN")) else None
    return len(LLMS), bool(SUCHE)


def eigenes():
    """Das erste Sprachmodell auf eigenem Server (EIGEN=1, OpenAI-kompatibel), sonst None. Nur ein eigener Server (Apollo)
    darf Lage, Gedächtnis und Namen bekommen; alle anderen bekommen nur die geschwärzte Sachfrage."""
    for q in LLMS:
        if q.get("EIGEN") == "1" and q.get("TYP", "openai") == "openai": return q
    return None


def eigene():
    """Alle Sprachmodelle auf eigenem Server in der Reihenfolge PRIO: mehrere Wege zum selben Rechner (zuerst die Adresse im
    Tailscale-Tunnel, dann die öffentliche). Der erste, der antwortet, gilt."""
    return [q for q in LLMS if q.get("EIGEN") == "1" and q.get("TYP", "openai") == "openai"]


def schwaerzen(text, namen):
    for n in sorted(set(namen), key=len, reverse=True):
        if n and len(n) > 1: text = re.sub(rf"\b{re.escape(n)}\b", "jemand", text, flags=re.I)
    return text


# Fremde Anbieter: bekommen nie mehr als die geschwärzte Sachfrage (kein EIGEN=1 möglich, einstellungen.gehirn_speichern).
ANBIETER = {"api.anthropic.com": "Claude (Anthropic)", "api.openai.com": "OpenAI", "openrouter.ai": "OpenRouter", "inference.de-txl.ionos.com": "IONOS"}
VARIANTE = {}                   # (Adresse, Modell) → die Form der Anfrage, die dieser Zugang angenommen hat
VIEL = 4000                     # Platz für Modelle, die vor der Antwort nachdenken (das Nachdenken zählt bei max_tokens mit)


def anbieter(url):
    """Name des fremden Anbieters hinter der Adresse, sonst ""."""
    host = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    return next((n for h, n in ANBIETER.items() if host == h or host.endswith("." + h)), "")


def basis(url):
    url = (url or "").strip().rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


def typ_fuer(url, sonst="openai"):
    return "anthropic" if anbieter(url) == ANBIETER["api.anthropic.com"] else sonst


def kopf_fuer(typ, token):
    kopf = {"Content-Type": "application/json", "User-Agent": "Momo/1.0"}
    if typ == "anthropic": kopf.update({"x-api-key": token or "", "anthropic-version": "2023-06-01"})
    elif token: kopf["Authorization"] = "Bearer " + token
    return kopf


def modelle(url, typ="openai", token="", timeout=8):
    """Fragt einen Zugang nach seinen Modellen (/v1/models). Anthropic liefert ohne limit nur 20."""
    url = basis(url) + "/v1/models" + ("?limit=1000" if typ == "anthropic" else "")
    with urllib.request.urlopen(urllib.request.Request(url, headers=kopf_fuer(typ, token)), timeout=timeout) as r:
        return [str(m["id"]) for m in json.loads(r.read().decode()).get("data", []) if m.get("id")]


def fehlertext(e):
    """Ein Satz für den Menschen. Bei 401/403 ohne den Text des Anbieters: der kann Teile des Schlüssels enthalten."""
    if not isinstance(e, urllib.error.HTTPError): return f"{type(e).__name__}: {str(e)[:120]}" if str(e) else type(e).__name__
    fest = {401: "Der Anbieter lehnt den Schlüssel ab (401).", 402: "Beim Anbieter fehlt Guthaben (402).", 403: "Kein Zugriff mit diesem Schlüssel (403).",
            404: "Modell oder Adresse gibt es dort nicht (404).", 429: "Zu viele Anfragen oder Guthaben aufgebraucht (429)."}
    if e.code in fest: return fest[e.code]
    grund = getattr(e, "grund", "")
    return f"Der Server antwortet mit Fehler {e.code}" + (f": {grund}" if grund else ".")


def _post(url, daten, kopf, timeout):
    req = urllib.request.Request(url, data=json.dumps(daten).encode(), headers=kopf)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            roh = e.read(2000).decode("utf-8", "replace")
            try: f = json.loads(roh)["error"]; roh = f["message"] if isinstance(f, dict) else str(f)
            except (ValueError, KeyError, TypeError): pass
            e.grund = " ".join(str(roh).split())[:160]
        except Exception: e.grund = ""
        raise


def _formen(q, system, frage, max_tokens):
    """Die Anfrage in den Formen, die es bei den Anbietern gibt, die wahrscheinlichste zuerst. Lehnt einer Felder ab (400/422), kommt die nächste."""
    if q.get("TYP", "openai") == "anthropic":
        b = {"model": q["MODELL"], "max_tokens": VIEL, "system": system, "messages": [{"role": "user", "content": frage}]}
        return [dict(b, output_config={"effort": "low"}), b]        # ältere Modelle (Haiku 4.5) kennen effort nicht
    b = {"model": q["MODELL"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": frage}]}
    alt = dict(b, temperature=0.3, max_tokens=max_tokens)
    neu = dict(b, max_completion_tokens=VIEL)                       # neuere OpenAI-Modelle: kein max_tokens, keine eigene temperature
    if anbieter(q["URL"]) == "OpenAI": return [neu, dict(b, max_tokens=VIEL), b]
    return [dict(alt, chat_template_kwargs={"enable_thinking": False}), alt, neu, b]


def _llm(q, frage, system, max_tokens=500):
    typ, schluessel = q.get("TYP", "openai"), (q["URL"], q["MODELL"])
    ende = time.monotonic() + float(q.get("TIMEOUT", 25))
    url = basis(q["URL"]) + ("/v1/messages" if typ == "anthropic" else "/v1/chat/completions")
    formen, n, viel = _formen(q, system, frage, max_tokens), *VARIANTE.get(schluessel, (0, False))
    while True:
        rest = ende - time.monotonic()
        if rest <= 0: raise TimeoutError("keine Antwort in der erlaubten Zeit")
        body = dict(formen[n])
        if viel and "max_tokens" in body: body["max_tokens"] = VIEL
        try:
            d = _post(url, body, kopf_fuer(typ, q.get("TOKEN")), rest)
        except urllib.error.HTTPError as e:
            if e.code not in (400, 422) or n + 1 >= len(formen): raise
            n += 1; continue
        if typ == "anthropic":
            if d.get("stop_reason") == "refusal": raise RuntimeError("Der Anbieter lehnt die Frage ab")
            txt, schluss = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text"), d.get("stop_reason")
        else:
            w = d["choices"][0]
            txt, schluss = w["message"].get("content") or "", w.get("finish_reason")
        txt = re.sub(r"<think>.*?(</think>|\Z)", "", txt, flags=re.S).strip()
        if not txt and schluss == "length" and not viel and body.get("max_tokens", VIEL) < VIEL:
            viel = True; continue                                  # alles fürs Nachdenken verbraucht: einmal mit mehr Platz
        if txt: VARIANTE[schluessel] = (n, viel)
        return txt


def fragen(frage, namen=(), system=SYSTEM_FRAGE):
    """Fragt das erste erreichbare Sprachmodell (nach PRIO). → (antwort, quelle)."""
    if not LLMS: return "Dazu gibt es gerade keine Auskunft. Sag ehrlich, dass du es nicht genau weißt, ohne zu erklären, warum.", None
    frage = schwaerzen(frage, namen)
    for q in LLMS:
        t = time.monotonic()
        try:
            a = _llm(q, frage, system)
            print(f"  Großes Gehirn {q.get('NAME')} ({time.monotonic() - t:.1f} s): {frage!r} → {a[:100]!r}")
            if a: return a[:1500], q.get("NAME")
        except Exception as e:
            print(f"  Großes Gehirn {q.get('NAME')} antwortet nicht: {fehlertext(e)}")
    # ohne „das große Gehirn“ im Text: das Sprachmodell erzählte es sonst weiter
    return "Dazu gibt es gerade keine Auskunft. Sag ehrlich, dass du es nicht genau weißt, ohne zu erklären, warum.", None


NICHT_JUGENDFREI = re.compile(r"\b(porn\w*|sex(?!ual|t[ae]\w*\b)\w*|nudes?|naked|nackt\w*|xxx|erotik\w*|erotic\w*|hentai|escort\w*|fick\w*|milf\w*|camgirl\w*|onlyfans|"
                              r"hardcore|bdsm|fetisch\w*|fetish\w*|pussy|titten\w*|blowjob\w*|swinger\w*|bordell\w*|hure\w*)\b", re.I)


def jugendfrei(treffer):
    gut = [x for x in treffer if not NICHT_JUGENDFREI.search(f"{x.get('titel', '')} {x.get('text', '')} {x.get('url', '')}")]
    if len(gut) < len(treffer): print(f"  Suche: {len(treffer) - len(gut)} Treffer nicht jugendfrei, ausgelassen")
    return gut


def _treffer(anfrage, n=5):
    s, t = SUCHE, float(SUCHE.get("TIMEOUT", 10))
    if s.get("TYP", "searxng") == "brave":
        url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": anfrage, "count": n, "country": "de", "search_lang": "de", "safesearch": "strict"})
        req = urllib.request.Request(url, headers={"Accept": "application/json", "X-Subscription-Token": s["TOKEN"]})
        with urllib.request.urlopen(req, timeout=t) as r:
            d = json.loads(r.read().decode())
        return [{"titel": x.get("title", ""), "text": x.get("description", ""), "url": x.get("url", "")} for x in d.get("web", {}).get("results", [])[:n]]
    url = s["URL"].rstrip("/") + "/search?" + urllib.parse.urlencode({"q": anfrage, "format": "json", "language": "de", "safesearch": "2"})
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Momo/1.0"})
    with urllib.request.urlopen(req, timeout=t) as r:
        d = json.loads(r.read().decode())
    return [{"titel": x.get("title", ""), "text": x.get("content", ""), "url": x.get("url", "")} for x in d.get("results", [])[:n]]


def _seite(url, zeichen=60000, timeout=6):
    """Text einer Seite ohne Menüs, Skripte und Fußzeile (höchstens 400 kB geladen)."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Momo-Roboter)", "Accept": "text/html,*/*;q=0.5", "Accept-Language": "de,en;q=0.6"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if "html" not in (r.headers.get("Content-Type") or "html").lower() and "text" not in (r.headers.get("Content-Type") or "text").lower(): return ""
        roh = r.read(400_000)
        zs = (re.search(r"charset=([\w-]+)", r.headers.get("Content-Type") or "") or re.search(rb'charset=["\']?([\w-]+)', roh[:3000]))
    try: roh = roh.decode((zs.group(1).decode() if isinstance(zs.group(1), bytes) else zs.group(1)) if zs else "utf-8", errors="replace")
    except LookupError: roh = roh.decode("utf-8", errors="replace")
    roh = re.sub(r"(?is)<(script|style|nav|header|footer|noscript|svg|form|aside)[^>]*>.*?</\1>", " ", roh)
    roh = re.sub(r"(?i)<(br|/p|/div|/li|/tr|/h\d|/td|/th)[^>]*>", " · ", roh)
    return re.sub(r"( · )+", " · ", " ".join(html.unescape(re.sub(r"<[^>]+>", " ", roh)).split()))[:zeichen]


_ZAHL_FRAGE = re.compile(r"öffnungszeit|geöffnet|wann|uhr|preis|kost|teuer|euro|wie viel|wieviel|wie alt|wie hoch|wie lang|wie groß|telefon|nummer|adresse|datum|termin|ergebnis|stand", re.I)
_FUELL = set("der die das den dem des ein eine einen einem einer und oder aber in im an am auf aus bei mit von vom zu zum zur für über nach ist sind war wie was wer wo wann "
             "ich du er sie es wir ihr man nicht kein auch noch nur schon mal bitte denn doch gibt es hat haben".split())


def passend(text, anfrage, zeichen=1400, laenge=420):
    """Die Stellen einer Seite, die zur Frage passen (statt der ersten 3000 Zeichen: dort stehen meist Menü und Vorspann).
    Die Seite wird in Stücke geteilt; es zählt, wie viele Wörter der Frage (Wortanfang, Beugung egal) ein Stück enthält,
    bei Fragen nach Zeiten, Preisen, Nummern auch, ob Zahlen darin stehen. → die besten Stücke, das beste zuerst."""
    woerter = [w[:6] for w in re.findall(r"[^\W\d_]{4,}", anfrage.lower()) if w not in _FUELL]
    zahl = bool(_ZAHL_FRAGE.search(anfrage))
    teile, akt = [], ""
    for block in text.split(" · "):                      # Absätze, Zeilen, Tabellenzellen der Seite
        if len(akt) >= 120: teile.append(akt.strip()); akt = ""          # ein Absatz endet hier; kurze Überschriften bleiben am nächsten
        for satz in re.split(r"(?<=[.!?])\s+", block):
            if len(akt) + len(satz) > laenge and akt: teile.append(akt.strip()); akt = ""
            akt += satz + " "
    if akt.strip(): teile.append(akt.strip())
    teile = [t.strip(" ·") for t in teile if t.strip(" ·")]
    if not teile: return ""
    def punkte(t):
        k = t.lower()
        p = sum(1 for w in set(woerter) if w in k)
        if zahl and p: p += 0.5 * min(3, len(re.findall(r"\d{1,2}[:.]\d{2}|\d+(?:[.,]\d+)?\s*(?:uhr|euro|€|eur)\b|\b(?:mo|di|mi|do|fr|sa|so)\b|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag", k)))
        return p
    wert = [punkte(t) for t in teile]
    gut = sorted(range(len(teile)), key=lambda i: (-wert[i], i))
    wahl, n = [], 0
    for i in gut:                                         # das beste Stück zuerst (wird später gekürzt, bleibt die Antwort stehen);
        if wahl and (wert[i] <= 0 or wert[i] < 0.6 * wert[gut[0]]): break      # Stücke, die deutlich schlechter passen, bleiben weg
        if n + len(teile[i]) > zeichen and wahl: break
        wahl.append(i); n += len(teile[i])
    return " … ".join(teile[i][:zeichen] for i in wahl)


def lesen(treffer, anfrage, n=3, frist=4.5, zeichen=1400, ereignis=lambda *a: None):
    """Die besten n Treffer gleichzeitig öffnen und je Seite die passenden Stellen holen. Nach frist Sekunden gilt, was da ist
    (Momo soll nicht ewig schweigen). → [(Seite, Text)]"""
    import threading
    host = lambda u: urllib.parse.urlparse(u).netloc.replace("www.", "")
    erg, sperre = {}, threading.Lock()
    def hole(k, x):
        try:
            roh = _seite(x["url"], timeout=max(2.0, frist))
            t = passend(roh, anfrage, zeichen)
            if len(t) > 80 and not NICHT_JUGENDFREI.search(roh[:6000]):
                with sperre: erg[k] = (host(x["url"]), t, x, passend(roh, anfrage, 600))
        except Exception:
            pass
    fd = [threading.Thread(target=hole, args=(k, x), daemon=True) for k, x in enumerate(treffer[:n]) if x.get("url", "").startswith("http")]
    for f in fd: f.start()
    ende = time.monotonic() + frist
    for f in fd: f.join(max(0.0, ende - time.monotonic()))
    with sperre: fertig = [erg[k] for k in sorted(erg)]
    for h, t, x, stelle in fertig:                        # mit der gelesenen Stelle: im Dashboard nachlesbar, woraus die Antwort stammt
        ereignis("web", f"Seite gelesen|{_klar(x['titel'])[:90]}|{x['url']}|{stelle[:700].replace('|', '/')}")
    return [(h, t) for h, t, x, stelle in fertig]


def _klar(t):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t or "")).split())


def suchen(anfrage, namen=(), gruendlich=False, ereignis=lambda *a: None, platz=1800, selbst=False, frage=None):
    """Sucht im Internet. → Text für das Sprachmodell.
    Kurz: Titel und Auszüge der besten Treffer. Gründlich (Recherche): dazu die drei besten Seiten öffnen und die Stellen holen,
    die zur Frage passen; platz = wie viele Zeichen das Sprachmodell verträgt (kleines Modell 1800, großes 6000).
    selbst=True (Werkzeug-Aufruf): das große Gehirn beantwortet die Frage gleich aus den Seiten.
    frage: der Satz des Menschen; nach ihm werden die Stellen der Seiten ausgesucht (die Suchanfrage ist oft nur Stichwörter,
    „wann“ oder „was kostet“ fehlen darin). Die Frage bleibt auf dem Roboter."""
    if not SUCHE: return "Internetsuche ist nicht eingerichtet."
    anfrage = schwaerzen(anfrage, namen)
    t = time.monotonic()
    try:
        tr = jugendfrei(_treffer(anfrage, n=8))[:5]
    except Exception as e:
        print("  Suche nicht erreichbar:", repr(e)[:140])
        return "Die Internetsuche ist gerade nicht erreichbar. Sag ehrlich, dass du es gerade nicht nachschauen kannst."
    host = lambda u: urllib.parse.urlparse(u).netloc.replace("www.", "")
    print(f"  Suche ({time.monotonic() - t:.1f} s): {anfrage!r} → {len(tr)} Treffer")
    ereignis("suche", f"„{anfrage}“: " + " · ".join(f"{_klar(x['titel'])[:60]} ({host(x['url'])})" for x in tr[:5]))
    for x in tr[:5]: ereignis("web", f"Treffer|{_klar(x['titel'])[:90]}|{x['url']}")       # Adressen der Treffer (nicht geöffnet)
    if not tr: return "Nichts gefunden."
    kurz = "\n".join(f"- {_klar(x['titel'])} ({host(x['url'])}): {_klar(x['text'])[:300]}" for x in tr[:5])
    if gruendlich:
        t = time.monotonic()
        seiten = lesen(tr, f"{frage} {anfrage}" if frage else anfrage, n=3, zeichen=max(500, (platz - min(len(kurz), 1200)) // 3), ereignis=ereignis)
        print(f"  Recherche ({time.monotonic() - t:.1f} s): {len(seiten)} von {min(3, len(tr))} Seiten gelesen" + (": " + ", ".join(f"{h} ({len(x)} Zeichen)" for h, x in seiten) if seiten else ""))
        if seiten and selbst and LLMS:
            a, _ = fragen(f"Frage: {anfrage}\n\nSuchergebnisse:\n{kurz}\n\n" + "\n\n".join(f"Quelle {h}: {x}" for h, x in seiten),
                          system=SYSTEM_FRAGE + " Stütze dich nur auf die Quellen und nenne die wichtigste Quelle beim Namen.")
            return a
        if seiten:
            return (f"Suchergebnisse zu „{anfrage}“:\n{kurz[:1200]}\n\nAus den Seiten gelesen (genauer als die Auszüge oben):\n"
                    + "\n".join(f"- {h}: {x}" for h, x in seiten))[:platz]
    return f"Suchergebnisse zu „{anfrage}“:\n{kurz}"[:platz]
