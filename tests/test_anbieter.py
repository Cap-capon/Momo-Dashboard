#!/usr/bin/env python3
"""Externe Sprachmodelle ohne echte Schlüssel: nachgestellte Anbieter, die sich so streng verhalten wie in ihrer Beschreibung
(OpenAI: unbekannte Felder und max_tokens abgelehnt; Claude: x-api-key, /v1/messages). Prüft Einrichten, Testen und Fragen."""
import http.server, json, os, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import einstellungen as ES, wissen as W
FEHLER = []
def check(was, ok, mehr=""):
    print(("  ✓ " if ok else "  ✗ ") + was + ("" if ok else f"   {mehr!r}"))
    if not ok: FEHLER.append(was)

S = {}
class Anbieter(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def aus(self, code, d):
        b = json.dumps(d).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def falsch(self, text, code=400): self.aus(code, {"error": {"message": text}})
    def zugang(self):
        a = self.server; h = self.headers
        a.agent = h.get("User-Agent"); a.schluessel = h.get("x-api-key") or h.get("Authorization")
        if a.art == "claude": return h.get("x-api-key") == "gut" and bool(h.get("anthropic-version")) and not h.get("Authorization")
        return h.get("Authorization") == "Bearer gut"
    def do_GET(self):
        if not self.zugang(): return self.falsch("Incorrect API key provided: geh***eim", 401)
        n = 25 if self.server.art == "claude" else 350
        if self.server.art == "claude" and "limit=1000" not in self.path: n = 20
        self.aus(200, {"data": [{"id": f"m{i:03d}"} for i in range(n)]})
    def do_POST(self):
        a = self.server; b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); a.post.append(b)
        if not self.zugang(): return self.falsch("Incorrect API key provided: geh***eim", 401)
        if a.langsam: time.sleep(a.langsam)
        if a.art == "claude":
            if self.path != "/v1/messages": return self.falsch("not found", 404)
            if set(b) - {"model", "max_tokens", "system", "messages", "output_config"}: return self.falsch("Extra inputs are not permitted")
            if b["model"] == "alt" and "output_config" in b: return self.falsch("This model does not support the effort parameter.")
            if b["model"] == "nein": return self.aus(200, {"stop_reason": "refusal", "content": []})
            return self.aus(200, {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "bereit"}]})
        if self.path != "/v1/chat/completions": return self.falsch("not found", 404)
        erlaubt = {"model", "messages", "temperature", "max_tokens", "max_completion_tokens"} | ({"chat_template_kwargs"} if a.art == "locker" else set())
        if a.art == "alles_zu": return self.falsch("Model is broken")
        if set(b) - erlaubt: return self.falsch("Unrecognized request argument supplied: " + ", ".join(set(b) - erlaubt))
        if a.art == "openai" and "max_tokens" in b: return self.falsch("Unsupported parameter: 'max_tokens'")
        if a.art == "openai" and "temperature" in b: return self.falsch("Unsupported value: 'temperature'")
        if b["model"] == "denkt" and b.get("max_tokens", 9999) < 2000: return self.aus(200, {"choices": [{"finish_reason": "length", "message": {"content": None}}]})
        self.aus(200, {"choices": [{"finish_reason": "stop", "message": {"content": "<think>hm</think>bereit"}}]})

def server(art):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Anbieter); s.art, s.post, s.agent, s.schluessel, s.langsam = art, [], "", "", 0
    threading.Thread(target=s.serve_forever, daemon=True).start(); s.url = f"http://127.0.0.1:{s.server_address[1]}"; S[art] = s; return s

for art in ("claude", "openai", "streng", "locker", "alles_zu"): server(art)
echt = W.anbieter
check("Anbieter an der Adresse erkannt", [echt(u) for u in ("https://api.anthropic.com", "https://api.openai.com", "https://openrouter.ai/api", "https://openai.inference.de-txl.ionos.com", "https://api.openai.com.boese.de", "http://100.64.0.10:8000")]
      == ["Claude (Anthropic)", "OpenAI", "OpenRouter", "IONOS", "", ""])
W.anbieter = lambda u: {S["claude"].url: "Claude (Anthropic)", S["openai"].url: "OpenAI"}.get(W.basis(u)) or echt(u)
def q(art, modell="m001", **k): return {"NAME": art, "URL": S[art].url, "MODELL": modell, "TOKEN": "gut", "TYP": "anthropic" if art == "claude" else "openai", **k}
def frag(z): return W._llm(z, "Wie hoch ist die Zugspitze?", W.SYSTEM_FRAGE)

for art in ("claude", "openai", "streng", "locker"):
    check(f"{art}: Antwort kommt an", frag(q(art)) == "bereit", S[art].post); check(f"{art}: nennt sich Momo", S[art].agent == "Momo/1.0", S[art].agent)
check("OpenAI: gleich beim ersten Versuch", len(S["openai"].post) == 1, S["openai"].post)
check("strenger Anbieter: ein zweiter Versuch ohne Zusatzfeld", len(S["streng"].post) == 2 and "chat_template_kwargs" not in S["streng"].post[1], S["streng"].post)
frag(q("streng")); check("danach gemerkt: nur noch eine Anfrage", len(S["streng"].post) == 3, len(S["streng"].post))
check("eigener Server: Zusatzfeld bleibt (nicht nachdenken)", S["locker"].post[0].get("chat_template_kwargs") == {"enable_thinking": False})
check("älteres Claude-Modell ohne effort", frag(q("claude", "alt")) == "bereit")
check("nachdenkendes Modell bekommt mehr Platz", frag(q("streng", "denkt")) == "bereit")
def wirft(z):
    try: frag(z); return None
    except Exception as e: return e
check("Claude lehnt ab: als Fehler, nicht als leere Antwort", isinstance(wirft(q("claude", "nein")), RuntimeError))
e = wirft(q("claude", TOKEN="geheim")); check("falscher Schlüssel: verständlich und ohne Schlüsselteile", "Schlüssel" in W.fehlertext(e) and "geh" not in W.fehlertext(e), W.fehlertext(e))
check("Fehlergrund des Anbieters steht da", "Model is broken" in W.fehlertext(wirft(q("alles_zu"))))
S["streng"].langsam = 1.0; t = time.monotonic(); e = wirft(q("streng", "neu", TIMEOUT="0.5")); check("Zeitgrenze gilt für alle Versuche zusammen", e is not None and time.monotonic() - t < .9, e); S["streng"].langsam = 0
W.LLMS = [q("claude", TOKEN="falsch"), q("openai")]
check("fällt einer aus, antwortet der nächste", W.fragen("Wer war Otto? Fragt Steffi", ["Steffi"]) == ("bereit", "openai"))
check("hinaus geht nur die Frage, ohne Namen", "Steffi" not in json.dumps(S["openai"].post[-1]) and len(S["openai"].post[-1]["messages"]) == 2)

with tempfile.TemporaryDirectory() as o:
    ES.ORDNER = o
    for name, url, typ in (("claude", "https://api.anthropic.com/v1", "anthropic"), ("openai", "https://api.openai.com/v1/", "openai"), ("ionos", "https://openai.inference.de-txl.ionos.com", "openai"), ("router", "https://openrouter.ai/api/v1", "openai")):
        f = ES.gehirn_speichern(name, url, "m", "gut"); d = ES._env(os.path.join(o, f"llm_{name}.env"))
        check(f"{name}: im Dashboard gespeichert als {typ}, hinter dem eigenen Server", not f and d["TYP"] == typ and d["PRIO"] == "50" and not d["URL"].endswith("/v1"), (f, d))
    check("fremder Anbieter nicht als eigener Server", "fremder Anbieter" in ES.gehirn_speichern("openai", "https://api.openai.com", "m", "gut", True))
    check("fremder Anbieter nur verschlüsselt", "https" in ES.gehirn_speichern("openai", "http://api.openai.com", "m", "gut"))
    check("alter Schlüssel geht nicht an eine neue Adresse", "Schlüssel" in ES.gehirn_speichern("claude", "https://api.openai.com", "m"))
    ES.gehirn_modelle(S["streng"].url, "", "claude"); check("auch nicht beim Abrufen der Modelle", S["streng"].schluessel is None, S["streng"].schluessel)
    check("eigener Server: wie bisher zuerst", not ES.gehirn_speichern("rtx", S["locker"].url, "m1", "gut", True) and ES._env(os.path.join(o, "llm_rtx.env"))["PRIO"] == "10")
    for art, n in (("claude", 25), ("openai", 350)):
        r = ES.gehirn_modelle(S[art].url, "gut"); check(f"{art}: alle {n} Modelle gelistet", len(r["modelle"]) == n, r)
        with open(os.path.join(o, f"llm_probe_{art}.env"), "w") as f: f.write("\n".join(f"{k}={v}" for k, v in q(art).items()))
        r = ES.gehirn_test(f"probe_{art}"); check(f"{art}: Knopf Testen geht", r["ok"] and r["antwort"] == "bereit", r)
    check("falscher Schlüssel beim Abrufen", "Schlüssel" in ES.gehirn_modelle(S["claude"].url, "falsch")["fehler"] or "Token" in ES.gehirn_modelle(S["claude"].url, "falsch")["fehler"])
print("ALLES GRÜN" if not FEHLER else f"{len(FEHLER)} FEHLER"); sys.exit(bool(FEHLER))
