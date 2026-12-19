#!/usr/bin/env python3
"""llm_server.py – kleiner Ersatz für llama-server im Dialog-Labor (tests/dialog_labor.py), läuft auf der CPU.

Lädt dieselbe GGUF-Datei wie Momo (z. B. Qwen3-1.7B-Q4_K_M) über llama-cpp-python, setzt die Nachrichten mit der
Chat-Vorlage aus der GGUF-Datei zusammen (enable_thinking wie bei llama-server --jinja) und streamt die Antwort im
selben Format wie llama-server (/v1/chat/completions, SSE). Werkzeug-Aufrufe im Qwen-Format (<tool_call>{…}</tool_call>)
werden wie bei llama-server als tool_calls gemeldet. Nicht nachgebildet: DRY-Strafe (llama-cpp-python kennt sie nicht).

Aufruf:  python3 llm_server.py modell.gguf [port]      (pip install llama-cpp-python jinja2)
"""
import json, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LLM, VORLAGE, SPERRE = None, None, threading.Lock()
PROTOKOLL = []                                   # jede Anfrage (Nachrichten, Antworttext) für die Auswertung


def laden(pfad, kontext=4096, faeden=2):
    global LLM, VORLAGE
    from llama_cpp import Llama
    import jinja2
    LLM = Llama(model_path=pfad, n_ctx=kontext, n_threads=faeden, n_threads_batch=faeden, verbose=False)
    env = jinja2.Environment(extensions=["jinja2.ext.loopcontrols"])
    env.filters["tojson"] = lambda x, **k: json.dumps(x, ensure_ascii=False)
    def fehler(m): raise ValueError(m)
    env.globals["raise_exception"] = fehler
    VORLAGE = env.from_string(LLM.metadata["tokenizer.chat_template"])


def prompt(body):
    kw = body.get("chat_template_kwargs") or {}
    return VORLAGE.render(messages=body["messages"], tools=body.get("tools") or None, add_generation_prompt=True, **kw)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass

    def do_GET(self):
        b = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        p = prompt(body)
        self.send_response(200); self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close"); self.end_headers()
        def raus(d):
            self.wfile.write(b"data: " + json.dumps(d).encode() + b"\n\n"); self.wfile.flush()
        text, gesendet, t0 = "", 0, time.monotonic()
        with SPERRE:
            n_prompt = len(LLM.tokenize(p.encode(), add_bos=False, special=True))
            for st in LLM.create_completion(p, stream=True, max_tokens=body.get("max_tokens", 160),
                                            temperature=body.get("temperature", 0.8), top_p=body.get("top_p", 0.95),
                                            top_k=body.get("top_k", 40), min_p=body.get("min_p", 0.05),
                                            presence_penalty=body.get("presence_penalty", 0.0),
                                            frequency_penalty=body.get("frequency_penalty", 0.0),
                                            repeat_penalty=body.get("repeat_penalty", 1.0), stop=["<|im_end|>", "<|endoftext|>"]):
                text += st["choices"][0]["text"]
                # Text bis zum Beginn eines Werkzeug-Blocks sofort weitergeben, Blöcke zurückhalten
                frei = text.split("<tool_call>")[0] if "<tool_call>" in text else text
                if "<tool_call>" not in text and re.search(r"<[a-z_/]*$", frei): frei = frei[:frei.rfind("<")]
                if len(frei) > gesendet:
                    raus({"choices": [{"delta": {"content": frei[gesendet:]}}]}); gesendet = len(frei)
        aufrufe = []
        for i, m in enumerate(re.findall(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", text, flags=re.S)):
            try:
                j = json.loads(m)
                aufrufe.append({"index": i, "id": f"call_{i}", "function": {"name": j.get("name", ""),
                                "arguments": json.dumps(j.get("arguments", {}), ensure_ascii=False)}})
            except ValueError:
                pass
        if aufrufe: raus({"choices": [{"delta": {"tool_calls": aufrufe}}]})
        dt = time.monotonic() - t0
        raus({"choices": [{"delta": {}}], "timings": {"prompt_n": n_prompt, "prompt_ms": 0, "predicted_per_second": 0, "gesamt_s": round(dt, 1)}})
        self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
        PROTOKOLL.append({"messages": body["messages"], "tools": [t["function"]["name"] for t in body.get("tools") or []],
                          "roh": text, "s": round(dt, 1), "prompt_token": n_prompt})


def starten(pfad, port):
    laden(pfad)
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever, daemon=True).start()


if __name__ == "__main__":
    starten(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 18179)
    print("llm_server bereit"); threading.Event().wait()
