#!/usr/bin/env bash
# grosshirn_einrichten.sh – Momos Zugänge nach draußen einrichten: weitere Sprachmodelle per API und Internetsuche.
#
# Momo fragt sie nur bei Bedarf (Werkzeuge grosshirn und suchen in gespraech.py, Code in wissen.py). Hören, Denken,
# Sprechen, Sehen und Menschen erkennen bleiben lokal und laufen auch ohne diese Zugänge (Briefing M7).
# Hinaus geht nur die Sachfrage bzw. der Suchbegriff, bekannte Namen ersetzt.
#
#   Sprachmodell  OpenAI-kompatibel: Workstation (vLLM/Ollama), OpenAI, Mistral, OpenRouter …  |  Anthropic (Claude)
#   Suche         SearXNG (eigene Instanz, ohne Konto, z. B. auf der Workstation)  |  Brave Search API (Schlüssel)
# Tokens werden unsichtbar eingegeben und nur auf dem Jetson gespeichert: /opt/momo/wissen/*.env (nur für momo lesbar).
# Aufruf am Jetson:  bash ~/inbetriebnahme/grosshirn_einrichten.sh
set -euo pipefail
ORDNER=/opt/momo/wissen
sudo mkdir -p "$ORDNER"; sudo chown momo:momo "$ORDNER"; sudo chmod 700 "$ORDNER"
PLAN=$(mktemp -d); trap 'rm -rf "$PLAN"' EXIT
cat > "$PLAN/einrichten.py" <<'PY'
import getpass, glob, json, os, re, sys, time, urllib.parse, urllib.request
plan, ordner = sys.argv[1], sys.argv[2]
aktionen = []

def env(p):
    try: return dict(z.strip().split("=", 1) for z in open(p) if "=" in z)
    except OSError: return None

def hole(url, daten=None, kopf=None, t=20):
    r = urllib.request.Request(url, data=json.dumps(daten).encode() if daten is not None else None,
                               headers={"Content-Type": "application/json", "User-Agent": "Momo/1.0", **(kopf or {})})
    with urllib.request.urlopen(r, timeout=t) as a: return json.loads(a.read().decode())

def speichern(name, inhalt):
    p = os.path.join(plan, name); open(p, "w").write(inhalt); aktionen.append(f"INSTALL {p} {os.path.join(ordner, name)}")

def wahl(frage, optionen):
    for i, o in enumerate(optionen, 1): print(f"  {i}  {o}")
    while True:
        a = input(f"{frage} [1]: ").strip() or "1"
        if a.isdigit() and 1 <= int(a) <= len(optionen): return int(a) - 1

def sprachmodell():
    art = wahl("Art", ["OpenAI-kompatibel (Workstation mit vLLM/Ollama, OpenAI, Mistral, OpenRouter …)", "Anthropic (Claude)"])
    name = re.sub(r"[^a-z0-9]+", "_", (input("Kurzname (z. B. workstation, claude): ").strip() or ("claude" if art else "workstation")).lower())
    if art == 1:
        url = input("Adresse [https://api.anthropic.com]: ").strip().rstrip("/") or "https://api.anthropic.com"
        token = getpass.getpass("API-Schlüssel (unsichtbar): ").strip()
        kopf = {"x-api-key": token, "anthropic-version": "2023-06-01"}
        try: modelle = [m["id"] for m in hole(url + "/v1/models", kopf=kopf)["data"]]
        except Exception as e: sys.exit(f"Keine Antwort von {url}/v1/models: {e}")
    else:
        url = input("Adresse (z. B. http://100.x.y.z:8000 oder https://api.openai.com): ").strip().rstrip("/")
        if url.endswith("/v1"): url = url[:-3]
        if not url.startswith("http"): url = "http://" + url
        token = getpass.getpass("Token / API-Schlüssel (unsichtbar, leer = keiner): ").strip()
        kopf = {"Authorization": "Bearer " + token} if token else {}
        try: modelle = [m["id"] for m in hole(url + "/v1/models", kopf=kopf)["data"]]
        except Exception as e: sys.exit(f"Keine Antwort von {url}/v1/models: {e}\n(Adresse, Port, Token, Tailscale prüfen)")
    modell = modelle[wahl("Welches Modell", modelle[:30])]
    lokal = re.match(r"https?://(100\.|10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|localhost)", url)
    prio = input(f"Reihenfolge (kleiner = zuerst gefragt) [{10 if lokal else 50}]: ").strip() or str(10 if lokal else 50)
    t = time.monotonic()
    frage = "Wie hoch ist die Zugspitze? Antworte in einem Satz auf Deutsch."
    try:
        if art == 1:
            d = hole(url + "/v1/messages", {"model": modell, "max_tokens": 80, "messages": [{"role": "user", "content": frage}]}, kopf, 60)
            a = "".join(b.get("text", "") for b in d.get("content", []))
        else:
            d = hole(url + "/v1/chat/completions", {"model": modell, "max_tokens": 80, "chat_template_kwargs": {"enable_thinking": False},
                     "messages": [{"role": "user", "content": frage}]}, kopf, 60)
            a = d["choices"][0]["message"].get("content", "")
        print(f"Test ({time.monotonic() - t:.1f} s): {a.strip()[:200]}")
    except Exception as e:
        sys.exit(f"Testfrage fehlgeschlagen: {e}")
    eigen = "0"
    if art == 0:
        print("  Steht dieses Sprachmodell auf einem eigenen Server (z. B. Apollo bei Koreva)? Dann darf Momo damit sprechen:")
        print("  es bekommt auch Lage, Gedächtnis und Namen. Bei fremden Anbietern (OpenAI, Mistral …) NEIN: die bekommen nur die Sachfrage.")
        eigen = "1" if input("  Eigener Server? [j/N]: ").strip().lower() in ("j", "ja", "y", "yes") else "0"
    speichern(f"llm_{name}.env", f"NAME={name}\nTYP={'anthropic' if art == 1 else 'openai'}\nURL={url}\nMODELL={modell}\n"
                                 f"TOKEN={token}\nPRIO={prio}\nTIMEOUT=25\nEIGEN={eigen}\n")

def suche():
    art = wahl("Suche", ["SearXNG (eigene Instanz, ohne Konto)", "Brave Search API (Schlüssel vorhanden)"])
    if art == 0:
        url = input("Adresse der SearXNG-Instanz (z. B. http://100.x.y.z:8888): ").strip().rstrip("/")
        if not url.startswith("http"): url = "http://" + url
        try:
            d = hole(url + "/search?" + urllib.parse.urlencode({"q": "Magdeburg Dom", "format": "json", "language": "de"}))
            print(f"Test: {len(d.get('results', []))} Treffer, z. B. {d['results'][0]['title'][:80] if d.get('results') else '–'}")
        except Exception as e:
            sys.exit(f"Keine JSON-Antwort von {url}: {e}\n(In settings.yml unter search: formats: [html, json] eintragen)")
        speichern("suche.env", f"TYP=searxng\nURL={url}\nTIMEOUT=10\n")
    else:
        token = getpass.getpass("Brave-Schlüssel (unsichtbar): ").strip()
        try:
            r = urllib.request.Request("https://api.search.brave.com/res/v1/web/search?q=Magdeburg%20Dom&count=3",
                                       headers={"Accept": "application/json", "X-Subscription-Token": token})
            d = json.loads(urllib.request.urlopen(r, timeout=15).read().decode())
            print(f"Test: {len(d.get('web', {}).get('results', []))} Treffer")
        except Exception as e:
            sys.exit(f"Brave antwortet nicht: {e}")
        speichern("suche.env", f"TYP=brave\nTOKEN={token}\nTIMEOUT=10\n")

def anzeigen():
    dateien = sorted(glob.glob(os.path.join(ordner, "*.env"))) + (["/opt/momo/grosshirn.env"] if os.path.exists("/opt/momo/grosshirn.env") else [])
    if not dateien: print("  (noch nichts eingerichtet – alles läuft lokal)")
    for p in dateien:
        d = env(p) or {}
        print(f"  {os.path.basename(p):24s} {d.get('TYP', 'openai'):9s} {d.get('URL', '')} {d.get('MODELL', '')}"
              f"{'  Reihenfolge ' + d['PRIO'] if 'PRIO' in d else ''}{'  (Token gespeichert)' if d.get('TOKEN') else ''}")
    return dateien

w = wahl("Was einrichten?", ["Sprachmodell hinzufügen (großes Gehirn)", "Internetsuche einrichten", "Anzeigen", "Eintrag entfernen"])
if w == 0: sprachmodell()
elif w == 1: suche()
elif w == 2: anzeigen()
else:
    d = anzeigen()
    if d: aktionen.append(f"REMOVE {d[wahl('Welchen entfernen', [os.path.basename(x) for x in d])]}")
open(os.path.join(plan, "aktionen"), "w").write("\n".join(aktionen) + "\n")
PY
python3 "$PLAN/einrichten.py" "$PLAN" "$ORDNER" < /dev/tty    # Eingaben von der Tastatur, nicht aus dem Skript
while read -r was a b; do
  case "$was" in
    INSTALL) sudo install -o momo -g momo -m 600 "$a" "$b"; echo "Gespeichert: $b (nur für momo lesbar)";;
    REMOVE)  sudo rm -f "$a"; echo "Entfernt: $a";;
  esac
done < "$PLAN/aktionen"
if grep -q . "$PLAN/aktionen" && systemctl is-active --quiet momo; then sudo systemctl restart momo; echo "Momo startet neu und kennt die neuen Zugänge."; fi
