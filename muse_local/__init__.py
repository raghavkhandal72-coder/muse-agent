"""Loopback-only, tool-free chat with a local Ollama daemon."""
import http.client
import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ASSETS = Path(__file__).parent
CATALOG = ("llama3.2:1b", "gemma3:1b")
LIMIT = 128 * 1024


def ollama(path, payload=None, timeout=10):
    # Never follow redirects or forward local prompts to an environment proxy.
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        body = None if payload is None else json.dumps(payload).encode()
        conn.request("GET" if body is None else "POST", "/api/" + path, body,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError("Ollama request failed")
        result = json.loads(response.read(4 * 1024 * 1024))
        if not isinstance(result, dict) or result.get("error"):
            raise OSError("Invalid Ollama response")
        return result
    finally:
        conn.close()


def local_models():
    models = ollama("tags").get("models")
    if not isinstance(models, list):
        raise OSError("Invalid model list")
    return sorted({m["name"] for m in models
                   if isinstance(m, dict) and isinstance(m.get("name"), str)
                   and m["name"] and "cloud" not in m["name"].lower()
                   and not (m.get("remote_model") or m.get("remote_host"))})


def respond(data):
    if not isinstance(data, dict):
        raise ValueError
    model = data.get("model")
    messages = data.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 11 or len(messages) % 2 == 0:
        raise ValueError
    for index, item in enumerate(messages):
        if (not isinstance(item, dict) or set(item) != {"role", "content"}
                or item["role"] != ("assistant" if index % 2 else "user")
                or not isinstance(item["content"], str) or not item["content"].strip()
                or len(item["content"]) > 8000):
            raise ValueError
    if model not in local_models():
        raise ValueError
    info = ollama("show", {"model": model})
    if info.get("remote_host") or info.get("remote_model"):
        raise ValueError
    reply = ollama("chat", {"model": model, "messages": messages,
                            "stream": False, "options": {"num_predict": 512}}, timeout=120)
    message = reply.get("message")
    text = message.get("content") if isinstance(message, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise OSError("Missing model response")
    return {"reply": text[:8000]}


def handle(handler):
    path = handler.path.partition("?")[0]
    if path not in ("/local-voice", "/local-voice.js", "/local-voice/models",
                    "/local-voice/chat", "/local-voice/pull"):
        return False

    def send(status, data, mime="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", mime + "; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
        return True

    host = handler.headers.get("Host")
    port = handler.server.server_port
    if (handler.client_address[0] != "127.0.0.1" or
            host not in (f"localhost:{port}", f"127.0.0.1:{port}") or
            any(h in handler.headers for h in ("Forwarded", "X-Forwarded-For", "CF-Connecting-IP"))):
        return send(403, {"error": "Local connections only"})
    try:
        if handler.command == "GET":
            if path == "/local-voice":
                return send(200, (ASSETS / "chat.html").read_bytes(), "text/html")
            if path == "/local-voice.js":
                return send(200, (ASSETS / "chat.js").read_bytes(), "text/javascript")
            if path == "/local-voice/models":
                return send(200, {"models": local_models(), "catalog": CATALOG})
        elif handler.command == "POST":
            if (handler.headers.get("Origin") != "http://" + host or
                    handler.headers.get_content_type() != "application/json"):
                return send(403, {"error": "Use the local Muse page"})
            length = int(handler.headers.get("Content-Length", "0"))
            if not 0 < length <= LIMIT:
                return send(413, {"error": "Clear the conversation or shorten your message."})
            data = json.loads(handler.rfile.read(length))
            if path == "/local-voice/chat":
                return send(200, respond(data))
            if path == "/local-voice/pull":
                if not isinstance(data, dict) or data.get("model") not in CATALOG:
                    raise ValueError
                result = ollama("pull", {"model": data["model"], "stream": False}, timeout=1200)
                if result.get("status") != "success":
                    raise OSError
                return send(200, {"installed": data["model"]})
    except (json.JSONDecodeError, OSError, http.client.HTTPException):
        return send(503, {"error": "Check that Ollama is running locally and the model is available."})
    except (TypeError, ValueError, RecursionError):
        return send(400, {"error": "Invalid request. Refresh the local model list."})
    return send(405, {"error": "Method not allowed"})


class LocalHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(302)
            self.send_header("Location", "/local-voice")
            self.end_headers()
        elif not handle(self):
            self.send_error(404)

    def do_POST(self):
        if not handle(self):
            self.send_error(404)
