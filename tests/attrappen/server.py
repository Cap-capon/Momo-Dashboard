"""Attrappen: llama-server (SSE wie llama.cpp, mit timings) und Workstation (OpenAI-kompatibel)."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ANFRAGEN = {"llama": [], "ws": []}


def tc(name, args): return {"name": name, "args": json.dumps(args)}


def plan(body):
    m = body["messages"]; last = m[-1]
    if last["role"] == "tool":
        c = " ".join(x["content"] for x in m if x["role"] == "tool")
        if "gespeichert" in c: return [], "Super! Jetzt erkenne ich dich wieder, Steffen."
        if "Zustimmung" in c: return [], "Okay, dann merke ich mir dein Gesicht nicht. Kein Problem!"
        if "384" in c: return [], "Der Mond ist ungefähr dreihundertvierundachtzigtausend Kilometer weit weg. Wahnsinn, oder?"
        if "Vollmond" in c: return [], "Der nächste Vollmond ist am vierundzwanzigsten November, steht im Mondkalender."
        return [], "Hm."
    u = last["content"].lower().split("]\n", 1)[-1]      # Lage-Zeile „[…]“ vorne gehört nicht zur Aussage
    if "eingeschaltet" in u: return [], "Hallo! Ich bin wach und da. Schön, dass ihr da seid!"
    if "nicht kennst" in u: return [tc("gesicht", {"ausdruck": "neugierig"})], "Oh, hallo! Wer bist du denn?"
    if "ich bin steffen" in u: return [tc("gesicht", {"ausdruck": "freude"})], "Hallo Steffen! Darf ich mir dein Gesicht und deinen Namen merken?"
    if u.strip().startswith("nein"): return [tc("kennenlernen", {"name": "Steffen"})], ""
    if u.strip().startswith("ja"): return [tc("kennenlernen", {"name": "Steffen"}), tc("gesicht", {"ausdruck": "begeistert"})], ""
    if "vollmond" in u: return [tc("suchen", {"anfrage": "nächster Vollmond Steffen"})], ""
    if "mond" in u: return [tc("grosshirn", {"frage": "Wie weit ist der Mond von der Erde entfernt? Steffen will es wissen."})], "Gute Frage!"
    if "gekommen" in u: return [tc("gesicht", {"ausdruck": "freude"})], "Steffen! Schön, dich zu sehen. Wie war dein Tag?"
    return [], "Hm, spannend. Erzähl mehr!"


class L(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"status":"ok"}')
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ANFRAGEN["llama"].append(body)
        tools, text = plan(body)
        if not body.get("tools"): tools = []
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        def ch(d, **extra): self.wfile.write(f"data: {json.dumps({'choices': [{'delta': d}], **extra})}\n\n".encode())
        for i, t in enumerate(tools):
            ch({"tool_calls": [{"index": i, "id": f"c{i}", "function": {"name": t["name"], "arguments": t["args"]}}]})
        for w in text.split(" "): ch({"content": w + " "})
        ch({}, timings={"prompt_n": 42, "prompt_ms": 80.0, "predicted_per_second": 15.0})
        self.wfile.write(b"data: [DONE]\n\n")


class W(BaseHTTPRequestHandler):
    """Workstation (OpenAI-kompatibel) und SearXNG-Suche (/search?format=json) in einem."""
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/v1/models"):
            d = {"data": [{"id": "test-modell"}]}
        elif self.path.startswith("/search"):
            ANFRAGEN.setdefault("suche", []).append(self.path)
            d = {"results": [{"title": "Vollmond-Kalender 2026", "content": "Der nächste Vollmond ist am 24. November 2026.",
                              "url": "https://www.beispiel-mondkalender.de/vollmond"},
                             {"title": "Mondphasen", "content": "Vollmond im November: 24.11.", "url": "https://mond.example/phasen"}]}
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps(d).encode())
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ANFRAGEN["ws"].append({"body": body, "auth": self.headers.get("Authorization")})
        self.send_response(200); self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"content": "Im Mittel etwa 384.400 Kilometer."}}]}).encode())


def starten(l_port, w_port):
    for port, h in ((l_port, L), (w_port, W)):
        threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", port), h).serve_forever, daemon=True).start()
